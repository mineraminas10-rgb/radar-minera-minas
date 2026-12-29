"""
Acesso HTTP único dos coletores. Toda requisição:
  - só vai a URL dentro das fontes oficiais (rotas.url_permitida), inclusive depois de redirecionamentos;
  - é registrada com: source_id, URL original, URL requisitada, parâmetros, data/hora, status HTTP,
    URL final, MIME, tamanho, hash, método de acesso, resultado e motivo de interrupção;
  - NUNCA contorna barreira: 401/403/429, CAPTCHA/antibot/autenticação => para, registra e devolve a lacuna
    (acesso manual autorizado, fonte pública alternativa ou integração formal). Sem retry em barreira.
Retry só para erro transitório de rede/5xx (poucas tentativas, espera crescente).
"""
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import requests

import rotas

USER_AGENT = "RadarDigitalMineraMinas/1.0 (coletor oficial; uso de dados publicos)"
BARREIRAS_STATUS = {401: "autenticacao_exigida", 403: "acesso_negado", 429: "limite_de_taxa"}
ASSINATURAS_BARREIRA = (
    "g-recaptcha", "h-captcha", "hcaptcha", "cf-turnstile", "cf-challenge", "captcha",
    "attention required! | cloudflare", "just a moment...", "access denied", "px-captcha",
)
# Aviso de rodapé ("Este site é protegido pelo reCAPTCHA"): a página veio inteira e nada foi pedido a quem lê. Só esta frase
# é ignorada; caixa de verificação, script ou desafio na mesma página continuam valendo como barreira.
_RE_AVISO_CAPTCHA = re.compile(r"(?:este site é )?protegid[oa] pel[oa] (?:google )?recaptcha\b")
EXTENSOES_DOCUMENTO = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".odt", ".ods", ".csv", ".txt")


class AcessoInterrompido(Exception):
    def __init__(self, resultado: str, motivo: str, registro: dict):
        self.resultado, self.motivo, self.registro = resultado, motivo, registro
        super().__init__(f"{resultado}: {motivo}")


class BarreiraDeAcesso(AcessoInterrompido):
    """CAPTCHA/401/403/429/antibot. Decisão: parar, registrar, não contornar."""


class ForaDaRota(AcessoInterrompido):
    pass


class LimiteDeRequisicoes(AcessoInterrompido):
    pass


def agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _descricao_erro(erro: Exception) -> str:
    """Preserva contexto de rede/TLS útil no log sem permitir linhas de log injetadas."""
    detalhe = re.sub(r"[\r\n]+", " ", str(erro)).strip()
    detalhe = re.sub(r"sk-[A-Za-z0-9_-]{10,}", "[redacted]", detalhe)
    return f"{type(erro).__name__}: {detalhe[:240]}" if detalhe else type(erro).__name__


def detectar_barreira_no_corpo(ctype: str, corpo: bytes) -> Optional[str]:
    if not (ctype.startswith("text/html") or ctype == "" or "xhtml" in ctype):
        return None
    amostra = _RE_AVISO_CAPTCHA.sub(" ", corpo[:200_000].decode("utf-8", "ignore").lower())
    for a in ASSINATURAS_BARREIRA:
        if a in amostra:
            return f"assinatura_antibot:{a}"
    return None


@dataclass
class Resposta:
    registro: dict
    corpo: bytes = b""
    url_final: str = ""
    content_type: str = ""
    status: int = 0

    @property
    def texto(self) -> str:
        return self.corpo.decode("utf-8", "replace")


class Acessador:
    def __init__(self, modulo: str, source_id: Optional[str] = None, sink: Optional[Callable[[dict], None]] = None,
                 session: Optional[requests.Session] = None, max_requisicoes: int = 200, timeout: int = 30,
                 tentativas: int = 3, espera: Callable[[float], None] = time.sleep, sem_checar_rota: bool = False,
                 hosts_autorizados: tuple = (), cache_dir: Optional[str] = None, aceitar: Optional[str] = None,
                 originais_dir: Optional[str] = None):
        self.modulo, self.source_id, self.sink = modulo, source_id, sink
        self.s = session or requests.Session()
        self.max_requisicoes, self.timeout, self.tentativas, self.espera = max_requisicoes, timeout, tentativas, espera
        self.sem_checar_rota = sem_checar_rota    # só testes com servidor local
        # Hosts das fontes cadastradas e ativas da regra em execução, além das rotas aprovadas em rotas.py.
        self.hosts_autorizados = tuple(h.lower() for h in hosts_autorizados)
        # Captura única: com RADAR_CACHE_CAPTURA, o mesmo endereço não é baixado duas vezes na mesma rodada.
        # Formato pedido à fonte: há API que responde XML quando ninguém pede JSON (Senado, ALMG).
        self.cabecalhos = {"User-Agent": USER_AGENT, **({"Accept": aceitar} if aceitar else {})}
        self.cache_dir = cache_dir or os.environ.get("RADAR_CACHE_CAPTURA") or None
        # Originais de uma recuperação que parou no meio (recuperacao.py): valem entre rodadas, até ela terminar.
        self.originais_dir = originais_dir
        self._guardados: Dict[tuple, List[str]] = {}
        self.reaproveitados = 0
        self.registros: List[dict] = []
        self.barreiras: List[dict] = []
        self.n = 0

    # -- registro --------------------------------------------------------------------
    def _novo(self, url, params, metodo):
        return {"modulo": self.modulo, "source_id": self.source_id, "url_original": url, "url_requisitada": url,
                "parametros": params or {}, "data_hora": agora_iso(), "status_http": None, "url_final": None,
                "mime": None, "tamanho": None, "hash": None, "metodo_acesso": metodo,
                "resultado": None, "motivo_interrupcao": None, "tentativa": 0}

    def _fechar(self, reg, resultado, motivo=None):
        reg["resultado"], reg["motivo_interrupcao"] = resultado, motivo
        self.registros.append(reg)
        if resultado == "barreira":
            self.barreiras.append({k: reg[k] for k in ("url_original", "status_http", "data_hora", "tentativa", "motivo_interrupcao")}
                                  | {"decisao": "parada; não contornado; lacuna enviada para acesso manual autorizado, fonte pública alternativa ou integração formal"})
        if self.sink:
            self.sink(reg)
        return reg

    def _checar_rota(self, reg, url, quando):
        if self.sem_checar_rota:
            return
        ok, motivo = rotas.url_permitida(url)
        if not ok and self.hosts_autorizados:
            p = urlparse(url)
            ok = p.scheme in ("http", "https") and (p.hostname or "").lower() in self.hosts_autorizados
        if not ok:
            self._fechar(reg, "fora_da_rota", f"{quando}:{motivo}")
            raise ForaDaRota("fora_da_rota", f"{quando}:{motivo}", reg)

    # -- captura única por rodada ----------------------------------------------------
    def _caminhos_cache(self, metodo: str, url: str, params, corpo) -> List[str]:
        chave = json.dumps([metodo, url, params or {}, corpo], sort_keys=True, ensure_ascii=False, default=str)
        return [os.path.join(d, sha256(chave.encode("utf-8"))) for d in (self.originais_dir, self.cache_dir) if d]

    def _do_cache(self, caminhos: List[str], reg: dict) -> Optional["Resposta"]:
        for caminho in caminhos:
            pronta = self._ler_guardado(caminho, reg)
            if pronta is not None:
                self._guardar([c for c in caminhos if c != caminho and not os.path.exists(c + ".json")], reg, pronta.corpo)
                self._guardados[(reg["url_requisitada"], reg["hash"])] = caminhos
                return pronta
        return None

    def _ler_guardado(self, caminho: str, reg: dict) -> Optional["Resposta"]:
        if not os.path.exists(caminho + ".json"):
            return None
        with open(caminho + ".json", encoding="utf-8") as f:
            meta = json.load(f)
        with open(caminho + ".bin", "rb") as f:
            corpo = f.read()
        if sha256(corpo) != meta["hash"]:
            return None  # arquivo incompleto ou alterado: baixa de novo
        reg.update({k: meta[k] for k in ("status_http", "url_requisitada", "url_final", "mime", "tamanho", "hash")})
        da_recuperacao = self.originais_dir and os.path.dirname(caminho) == self.originais_dir
        reg["metodo_acesso"] = "reaproveitado_da_recuperacao" if da_recuperacao else "reaproveitado_da_rodada"
        self.reaproveitados += 1
        self._fechar(reg, "ok")
        return Resposta(registro=reg, corpo=corpo, url_final=reg["url_final"], content_type=reg["mime"], status=reg["status_http"])

    def _guardar(self, caminhos: List[str], reg: dict, corpo: bytes) -> None:
        for caminho in caminhos:
            os.makedirs(os.path.dirname(caminho), exist_ok=True)
            with open(caminho + ".bin", "wb") as f:
                f.write(corpo)
            with open(caminho + ".json", "w", encoding="utf-8") as f:
                json.dump({k: reg[k] for k in ("status_http", "url_requisitada", "url_final", "mime", "tamanho", "hash")}, f)

    def descartar(self, reg: Optional[dict]) -> None:
        """O conteúdo guardado não serviu (não abriu no formato combinado): a próxima tentativa pede de novo à fonte."""
        for caminho in self._guardados.pop((reg.get("url_requisitada"), reg.get("hash")), []) if reg else []:
            for fim in (".json", ".bin"):
                if os.path.exists(caminho + fim):
                    os.remove(caminho + fim)

    # -- GET e POST ------------------------------------------------------------------
    def get(self, url: str, params: Optional[dict] = None, metodo_acesso: str = "http_get", max_bytes: int = 50_000_000) -> Resposta:
        return self._requisitar("GET", url, params, None, metodo_acesso, max_bytes)

    def post_json(self, url: str, corpo: dict, params: Optional[dict] = None, metodo_acesso: str = "http_post_json",
                  max_bytes: int = 50_000_000) -> Resposta:
        """Consulta (somente leitura) em API que recebe os filtros no corpo. Mesmas regras de rota, barreira e registro."""
        return self._requisitar("POST", url, params, corpo, metodo_acesso, max_bytes)

    def post_formulario(self, url: str, corpo: dict, params: Optional[dict] = None, metodo_acesso: str = "http_post_form",
                        max_bytes: int = 50_000_000) -> Resposta:
        """Busca pública que só responde a formulário (somente leitura). Mesmas regras de rota, barreira e registro."""
        return self._requisitar("FORM", url, params, corpo, metodo_acesso, max_bytes)

    def _requisitar(self, metodo: str, url: str, params: Optional[dict], corpo_json: Optional[dict], metodo_acesso: str,
                    max_bytes: int) -> Resposta:
        reg = self._novo(url, params, metodo_acesso)
        if corpo_json is not None:
            reg["parametros"] = {**reg["parametros"], "corpo": dict(corpo_json)}
        if self.n >= self.max_requisicoes:
            self._fechar(reg, "limite", f"limite de {self.max_requisicoes} requisições por rodada")
            raise LimiteDeRequisicoes("limite", reg["motivo_interrupcao"], reg)
        self._checar_rota(reg, url, "url_inicial")
        cache = self._caminhos_cache(metodo, url, params, corpo_json)
        pronta = self._do_cache(cache, reg)
        if pronta is not None:
            return pronta
        ultimo_erro = None
        for tent in range(1, self.tentativas + 1):
            reg["tentativa"] = tent
            self.n += 1
            try:
                if metodo in ("POST", "FORM"):
                    r = self.s.post(url, params=params, **{"json" if metodo == "POST" else "data": corpo_json}, timeout=self.timeout,
                                    headers=self.cabecalhos, allow_redirects=False)
                else:
                    r = self.s.get(url, params=params, timeout=self.timeout, headers=self.cabecalhos, allow_redirects=True)
            except (requests.Timeout, requests.ConnectionError) as e:
                ultimo_erro = _descricao_erro(e)
                if tent < self.tentativas:
                    self.espera(min(30, 2 ** tent))
                    continue
                self._fechar(reg, "erro_rede", ultimo_erro)
                raise AcessoInterrompido("erro_rede", ultimo_erro, reg)
            reg["status_http"] = r.status_code
            reg["url_requisitada"] = getattr(r.request, "url", url) if getattr(r, "request", None) is not None else url
            reg["url_final"] = r.url
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            reg["mime"] = ctype
            corpo = r.content or b""
            reg["tamanho"], reg["hash"] = len(corpo), sha256(corpo)
            self._checar_rota(reg, r.url, "apos_redirecionamento")
            if r.status_code in BARREIRAS_STATUS:
                motivo = f"{r.status_code}:{BARREIRAS_STATUS[r.status_code]}"
                self._fechar(reg, "barreira", motivo)
                raise BarreiraDeAcesso("barreira", motivo, reg)
            if r.status_code >= 500 and tent < self.tentativas:
                self.espera(min(30, 2 ** tent))
                continue
            if r.status_code >= (300 if metodo == "POST" else 400):  # POST não segue redirecionamento
                self._fechar(reg, "erro_http", f"{r.status_code}")
                raise AcessoInterrompido("erro_http", f"HTTP {r.status_code}", reg)
            b = detectar_barreira_no_corpo(ctype, corpo)
            if b:
                self._fechar(reg, "barreira", b)
                raise BarreiraDeAcesso("barreira", b, reg)
            if len(corpo) > max_bytes:
                self._fechar(reg, "erro_http", f"corpo maior que {max_bytes} bytes")
                raise AcessoInterrompido("erro_http", reg["motivo_interrupcao"], reg)
            self._guardar(cache, reg, corpo)
            self._guardados[(reg["url_requisitada"], reg["hash"])] = cache
            self._fechar(reg, "ok")
            return Resposta(registro=reg, corpo=corpo, url_final=r.url, content_type=ctype, status=r.status_code)
        raise AcessoInterrompido("erro_http", ultimo_erro or "falha", reg)   # pragma: no cover

    # -- download em fluxo para arquivos grandes --------------------------------------
    def baixar_arquivo(self, url: str, destino: str, max_bytes: int, mimes_aceitos: Optional[tuple] = None,
                       metodo_acesso: str = "http_get_stream") -> dict:
        reg = self._novo(url, None, metodo_acesso)
        self._checar_rota(reg, url, "url_inicial")
        parte = destino + ".part"
        ultimo_erro = None

        for tent in range(1, self.tentativas + 1):
            if self.n >= self.max_requisicoes:
                self._fechar(reg, "limite", f"limite de {self.max_requisicoes} requisições por rodada")
                raise LimiteDeRequisicoes("limite", reg["motivo_interrupcao"], reg)
            self.n += 1
            reg["tentativa"] = tent
            r = None
            preservar_parte = False
            offset = os.path.getsize(parte) if os.path.exists(parte) else 0
            headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
            if offset:
                headers["Range"] = f"bytes={offset}-"
            try:
                r = self.s.get(url, stream=True, timeout=self.timeout, headers=headers, allow_redirects=True)
                reg.update(status_http=r.status_code, url_final=r.url)
                ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                reg["mime"] = ctype
                self._checar_rota(reg, r.url, "apos_redirecionamento")
                if r.status_code in BARREIRAS_STATUS:
                    m = f"{r.status_code}:{BARREIRAS_STATUS[r.status_code]}"
                    self._fechar(reg, "barreira", m)
                    raise BarreiraDeAcesso("barreira", m, reg)
                if r.status_code >= 500:
                    ultimo_erro = f"HTTP {r.status_code}"
                    if tent < self.tentativas:
                        preservar_parte = os.path.exists(parte)
                        self.espera(min(30, 2 ** tent))
                        continue
                    self._fechar(reg, "erro_http", ultimo_erro)
                    raise AcessoInterrompido("erro_http", ultimo_erro, reg)
                if r.status_code >= 400:
                    self._fechar(reg, "erro_http", str(r.status_code))
                    raise AcessoInterrompido("erro_http", f"HTTP {r.status_code}", reg)
                if ctype.startswith("text/html"):
                    self._fechar(reg, "barreira" if "captcha" in r.text[:200000].lower() else "erro_http",
                                 "recebido HTML no lugar do arquivo")
                    raise AcessoInterrompido("erro_http", "recebido HTML no lugar do arquivo", reg)
                if mimes_aceitos and ctype not in mimes_aceitos:
                    self._fechar(reg, "erro_http", f"MIME inesperado: {ctype}")
                    raise AcessoInterrompido("erro_http", f"MIME inesperado: {ctype}", reg)

                content_range = r.headers.get("Content-Range", "")
                total_esperado = None
                if r.status_code == 206:
                    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", content_range.strip(), re.I)
                    if not match or int(match.group(1)) != offset:
                        self._fechar(reg, "erro_http", f"Content-Range inválido para offset {offset}")
                        raise AcessoInterrompido("erro_http", reg["motivo_interrupcao"], reg)
                    fim = int(match.group(2))
                    if fim < offset:
                        self._fechar(reg, "erro_http", "intervalo parcial inválido")
                        raise AcessoInterrompido("erro_http", reg["motivo_interrupcao"], reg)
                    bytes_resposta = fim - offset + 1
                    total_esperado = None if match.group(3) == "*" else int(match.group(3))
                else:
                    # A fonte pode ignorar Range. Nesse caso, reinicia o arquivo em vez de anexar bytes duplicados.
                    offset = 0
                    bytes_resposta = None

                declarado = int(r.headers.get("Content-Length") or 0)
                if declarado and declarado > max_bytes:
                    self._fechar(reg, "erro_http", f"tamanho declarado {declarado} > limite {max_bytes}")
                    raise AcessoInterrompido("erro_http", reg["motivo_interrupcao"], reg)
                esperado_corpo = declarado or bytes_resposta
                if esperado_corpo and offset + esperado_corpo > max_bytes:
                    self._fechar(reg, "erro_http", f"download excederia o limite {max_bytes}")
                    raise AcessoInterrompido("erro_http", reg["motivo_interrupcao"], reg)
                modo = "ab" if offset and r.status_code == 206 else "wb"
                total_bloco = 0
                with open(parte, modo) as f:
                    for bloco in r.iter_content(chunk_size=1 << 20):
                        if not bloco:
                            continue
                        total_bloco += len(bloco)
                        if (offset + total_bloco) > max_bytes:
                            self._fechar(reg, "erro_http", f"download passou do limite {max_bytes}")
                            raise AcessoInterrompido("erro_http", reg["motivo_interrupcao"], reg)
                        f.write(bloco)
                if esperado_corpo and total_bloco != esperado_corpo:
                    self._fechar(reg, "erro_http", f"download truncado: {total_bloco} de {esperado_corpo} bytes nesta resposta")
                    raise AcessoInterrompido("erro_http", reg["motivo_interrupcao"], reg)
                tamanho_final = os.path.getsize(parte)
                if total_esperado is not None and tamanho_final != total_esperado:
                    self._fechar(reg, "erro_http", f"download incompleto: {tamanho_final} de {total_esperado} bytes")
                    raise AcessoInterrompido("erro_http", reg["motivo_interrupcao"], reg)
                h = hashlib.sha256()
                with open(parte, "rb") as f:
                    for bloco in iter(lambda: f.read(1 << 20), b""):
                        h.update(bloco)
                os.replace(parte, destino)
                reg.update(tamanho=tamanho_final, hash=h.hexdigest())
                self._fechar(reg, "ok")
                return reg
            except (requests.Timeout, requests.ConnectionError,
                    requests.exceptions.ChunkedEncodingError) as e:
                ultimo_erro = _descricao_erro(e)
                if tent < self.tentativas:
                    preservar_parte = os.path.exists(parte)
                    self.espera(min(30, 2 ** tent))
                    continue
                self._fechar(reg, "erro_rede", ultimo_erro)
                raise AcessoInterrompido("erro_rede", ultimo_erro, reg) from e
            finally:
                if r is not None:
                    r.close()
                if not preservar_parte and os.path.exists(parte):
                    os.remove(parte)

        self._fechar(reg, "erro_rede", ultimo_erro or "falha")
        raise AcessoInterrompido("erro_rede", ultimo_erro or "falha", reg)

# -- expansão documental reproduzível e limitada -------------------------------------
def inventariar_links(html: str, base_url: str, limite: int = 40) -> List[dict]:
    """Inventaria links de anexos/documentos de uma página oficial ANTES da interpretação.
    Ordem = ordem de aparição na página; duplicados removidos; só URLs dentro das fontes oficiais; teto `limite`."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    vistos, saida = set(), []
    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        url = urljoin(base_url, href)
        url = url.split("#")[0]
        if url in vistos:
            continue
        vistos.add(url)
        caminho = urlparse(url).path.lower()
        ext = next((e for e in EXTENSOES_DOCUMENTO if caminho.endswith(e)), None)
        ok, motivo = rotas.url_permitida(url)
        saida.append({"url": url, "texto": a.get_text(" ", strip=True)[:200], "extensao": ext, "permitido": ok, "motivo": motivo})
    docs = [x for x in saida if x["extensao"] and x["permitido"]]
    return docs[:limite]


class LimiteDeBuscas:
    """Busca complementar só por template versionado, com tentativas limitadas e parada quando a evidência
    obrigatória já está coberta. Cada busca registra a lacuna que a motivou (vai para Log_Busca em `parametros`)."""

    def __init__(self, maximo: int = 3):
        self.maximo, self.feitas = maximo, []

    def pode(self, lacuna: str, evidencia_ja_coberta: bool) -> bool:
        if evidencia_ja_coberta:
            return False
        return len(self.feitas) < self.maximo

    def registrar(self, template: str, consulta: str, lacuna: str):
        if len(self.feitas) >= self.maximo:
            raise LimiteDeRequisicoes("limite", f"máximo de {self.maximo} buscas complementares", {})
        self.feitas.append({"template": template, "consulta": consulta, "lacuna": lacuna, "data_hora": agora_iso()})
