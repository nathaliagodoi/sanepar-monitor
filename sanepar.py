import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

SITUACOES = {
    1: "Manutenção Prevista",
    2: "Manutenção em Execução",
    3: "Abastecimento em Normalização",
    4: "Abastecimento Normalizado"
}

PORTAL_ORIGIN = "https://portal.sanepar.com.br"

HEADERS_PORTAL = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Origin": PORTAL_ORIGIN,
    "Referer": f"{PORTAL_ORIGIN}/",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-site"
}


def criar_sessao():
    session = requests.Session()
    retries = Retry(
        total=3,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"]
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))
    session.headers.update(HEADERS_PORTAL)
    return session


def consultar_cep(cep):
    session = criar_sessao()

    # -------------------------
    # 1 - Descobrir coordenadas
    # -------------------------
    geo_url = (
        "https://geocode.arcgis.com/arcgis/rest/services/"
        "World/GeocodeServer/findAddressCandidates"
    )

    geo_params = {
        "SingleLine": cep,
        "countryCode": "BRA",
        "maxSuggestions": 1,
        "outFields": "*",
        "outSR": 4326,
        "f": "json"
    }

    geo_resp = session.get(geo_url, params=geo_params, timeout=30)
    geo_resp.raise_for_status()

    if not geo_resp.text.strip():
        print("Aviso: Resposta vazia do serviço de geocodificação.")
        return []

    geo = geo_resp.json()
    candidatos = geo.get("candidates", [])

    if not candidatos:
        print(f"Aviso: Nenhuma coordenada encontrada para o CEP {cep}.")
        return []

    x = candidatos[0]["location"]["x"]
    y = candidatos[0]["location"]["y"]

    # -------------------------
    # 2 - Consultar a Sanepar
    # -------------------------
    query_url = (
        "https://server.sanepar.com.br/server/rest/services/"
        "Agua/manobras_site/MapServer/0/query"
    )

    params = {
        "f": "json",
        "where": "1=1",
        "returnGeometry": "false",
        "returnZ": "true",
        "outFields": "*",
        "geometryType": "esriGeometryPoint",
        "spatialRel": "esriSpatialRelIntersects",
        "inSR": 4326,
        "outSR": 4326,
        "geometry": f'{{"x":{x},"y":{y}}}'
    }

    resp = session.get(query_url, params=params, timeout=30)

    if resp.status_code == 403 or not resp.text.strip():
        print(
            f"Erro na consulta Sanepar. Status HTTP: {resp.status_code} | "
            f"Body: {resp.text[:300]}"
        )
        return []

    try:
        resposta = resp.json()
    except ValueError:
        print(
            f"Erro: Resposta não é JSON válido (Status {resp.status_code}). "
            f"Conteúdo: {resp.text[:300]}"
        )
        return []

    if "error" in resposta:
        print(f"Erro retornado pelo ArcGIS: {resposta['error']}")
        return []

    resultado = []

    for item in resposta.get("features", []):
        dados = item.get("attributes", {})
        situacao_cod = dados.get("man_situacao")

        resultado.append({
            "protocolo": dados.get("man_protocolo", "N/A"),
            "inicio": dados.get("man_previsao_inicio", "Não informado"),
            "fim": dados.get("man_previsao_fim", "Não informado"),
            "normalizacao": dados.get("man_normalizacao_previsao", "Não informado"),
            "situacao": SITUACOES.get(situacao_cod, str(situacao_cod)),
            "motivo": dados.get("man_motivo", "Não informado")
        })

    return resultado


def montar_mensagem(registros):
    if not registros:
        return "✅ Nenhuma parada programada encontrada. O banho tá garantido 🎉🎉🎉"

    mensagem = "🚨 SANEPAR - OCORRÊNCIAS ENCONTRADAS\n\n"

    for item in registros:
        mensagem += (
            f"📍 Situação: {item['situacao']}\n"
            f"🛠 Motivo: {item['motivo']}\n"
            f"🕒 Início: {item['inicio']}\n"
            f"🕒 Fim: {item['fim']}\n"
            f"💧 Normalização: {item['normalizacao']}\n"
            f"\n━━━━━━━━━━━━━━━━━━\n\n"
        )

    return mensagem