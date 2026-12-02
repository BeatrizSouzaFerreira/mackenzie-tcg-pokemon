import argparse
import logging
import time
from datetime import date, datetime, timedelta, timezone

import requests

from src.config import Settings, load_settings
from src.storage import LakeStorage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

BRT = timezone(timedelta(hours=-3))


def today_brt() -> date:
    return datetime.now(BRT).date()


def fetch_bytes(url: str, headers: dict[str, str], timeout: int = 30) -> bytes:
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp.content


def save_raw_if_absent(storage: LakeStorage, key: str, payload: bytes) -> bool:
    if storage.object_exists(key):
        logger.info("[SKIP] Chave já existe (imutável): %s", key)
        return False
    storage.upload_bytes(key, payload, content_type="application/json")
    logger.info("[OK] Gravado em raw: %s (%d bytes)", key, len(payload))
    return True


def run_collection(
    settings: Settings,
    storage: LakeStorage,
    ref_date: date,
) -> dict[str, str]:
    gid = settings.group_id
    date_iso = ref_date.isoformat()
    tcg_headers = {"User-Agent": settings.user_agent, "Accept": "application/json"}
    bcb_headers = {"User-Agent": settings.user_agent, "Accept": "application/json"}

    results: dict[str, str] = {}

    # 1. TCGCSV: products e prices (e groups para metadados)
    tcg_targets = [
        (
            f"raw/tcgplayer/group_id={gid}/data={date_iso}/products.json",
            f"https://tcgcsv.com/tcgplayer/3/{gid}/products",
        ),
        (
            f"raw/tcgplayer/group_id={gid}/data={date_iso}/prices.json",
            f"https://tcgcsv.com/tcgplayer/3/{gid}/prices",
        ),
        (
            f"raw/tcgplayer/group_id={gid}/data={date_iso}/groups.json",
            "https://tcgcsv.com/tcgplayer/3/groups",
        ),
    ]

    for key, url in tcg_targets:
        if storage.object_exists(key):
            logger.info("[SKIP] Já coletado hoje: %s", key)
            results[key] = "skipped"
            continue
        payload = fetch_bytes(url, headers=tcg_headers)
        save_raw_if_absent(storage, key, payload)
        results[key] = "written"
        time.sleep(0.2)  # Pausa >= 100ms exigida pelo TCGCSV

    # 2. PTAX do Banco Central (formato MM-DD-AAAA)
    ptax_key = f"raw/bcb_ptax/group_id={gid}/data={date_iso}/cotacao.json"
    if storage.object_exists(ptax_key):
        logger.info("[SKIP] Já coletado hoje: %s", ptax_key)
        results[ptax_key] = "skipped"
    else:
        ptax_date = ref_date.strftime("%m-%d-%Y")
        ptax_url = (
            "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
            f"CotacaoMoedaDia(moeda=@moeda,dataCotacao=@dataCotacao)"
            f"?@moeda='USD'&@dataCotacao='{ptax_date}'&$format=json"
        )
        payload = fetch_bytes(ptax_url, headers=bcb_headers)
        save_raw_if_absent(storage, ptax_key, payload)
        results[ptax_key] = "written"

    # 3. CDI no SGS do Banco Central - série 12 (janela de 7 dias para cobrir fins de semana/feriados)
    cdi_key = f"raw/bcb_cdi/group_id={gid}/data={date_iso}/cdi.json"
    if storage.object_exists(cdi_key):
        logger.info("[SKIP] Já coletado hoje: %s", cdi_key)
        results[cdi_key] = "skipped"
    else:
        inicio = (ref_date - timedelta(days=7)).strftime("%d/%m/%Y")
        fim = ref_date.strftime("%d/%m/%Y")
        cdi_url = (
            "https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados"
            f"?formato=json&dataInicial={inicio}&dataFinal={fim}"
        )
        payload = fetch_bytes(cdi_url, headers=bcb_headers)
        save_raw_if_absent(storage, cdi_key, payload)
        results[cdi_key] = "written"

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Coletor diário TCGCSV + PTAX + CDI")
    parser.add_argument(
        "--data",
        type=str,
        default=None,
        help="Data de referência no formato YYYY-MM-DD (padrão: hoje em Brasília)",
    )
    args = parser.parse_args()
    ref_date = date.fromisoformat(args.data) if args.data else today_brt()

    settings = load_settings()
    storage = LakeStorage(settings)
    logger.info(
        "Iniciando coleta para coleção %s (group_id=%d) na data %s",
        settings.collection_name,
        settings.group_id,
        ref_date.isoformat(),
    )
    run_collection(settings, storage, ref_date)
    logger.info("Coleta finalizada com sucesso.")


if __name__ == "__main__":
    main()