#!/usr/bin/env bash
# Completa a cadeia de certificados de um site oficial que manda o intermediário errado ou não manda (a verificação SSL
# continua ligada). Rodar na raiz do repositório. Uso: cadeia_tls.sh [site]; sem argumento, a ANM.
# Mesmo passo de coletor.yml, em arquivo para o coletor_regras.yml usar.
set -e
mkdir -p .scm_dump/certs && cd .scm_dump/certs
CERTIFI="$(python -c 'import certifi; print(certifi.where())')"
H="${1:-dadosabertos.anm.gov.br}"
echo | openssl s_client -connect "$H:443" -servername "$H" -showcerts -CAfile "$CERTIFI" > "$H.txt" 2>&1 || true
openssl x509 -in <(awk '/BEGIN CERTIFICATE/{f=1} f{print} /END CERTIFICATE/{exit}' "$H.txt") -out leaf.pem 2>/dev/null || { echo "não consegui ler o certificado de $H"; exit 0; }
if openssl verify -CAfile "$CERTIFI" leaf.pem >/dev/null 2>&1; then
  cp "$CERTIFI" bundle.pem
  echo "Cadeia TLS já completa; usando bundle certifi."
  exit 0
fi
AIA="$(openssl x509 -in leaf.pem -noout -text | grep -A1 'CA Issuers' | grep -o 'http[^ ]*' | head -1)"
echo "Intermediário informado pelo certificado: ${AIA:-nenhum}"
[ -n "$AIA" ] || exit 0
curl -fsSL --max-time 30 "$AIA" -o inter.bin || { echo "falha ao baixar o intermediário"; exit 0; }
openssl x509 -inform DER -in inter.bin -out inter.pem 2>/dev/null || openssl x509 -inform PEM -in inter.bin -out inter.pem 2>/dev/null || { echo "intermediário ilegível"; exit 0; }
if openssl verify -CAfile "$CERTIFI" -untrusted inter.pem leaf.pem; then
  cat "$CERTIFI" inter.pem > bundle.pem
  echo "Intermediário confiável verificado."
else
  echo "Intermediário não encadeia até raiz confiável; não será usado."
fi
