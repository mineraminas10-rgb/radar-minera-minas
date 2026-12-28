"""Dado pessoal que não pode ficar no trecho guardado como prova."""
import re
from typing import Optional

_RE_CPF = re.compile(r"(?<!\d)\d{3}\.(\d{3})\.(\d{3})-\d{2}(?!\d)")


def sem_cpf(texto: Optional[str]) -> Optional[str]:
    """Esconde CPF com pontuação, no formato ***.222.333-**, sem mudar o tamanho do texto. Onze dígitos soltos ficam
    como estão: podem ser número de processo. Aplicar antes de cortar o trecho, para não sobrar CPF pela metade."""
    return _RE_CPF.sub(r"***.\1.\2-**", texto) if texto else texto
