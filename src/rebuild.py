import logging

from src.config import load_settings
from src.gold import rebuild_gold
from src.silver import rebuild_silver
from src.storage import LakeStorage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> None:
    settings = load_settings()
    storage = LakeStorage(settings)
    logger.info("=== Iniciando reconstrução completa (Silver -> Gold) a partir do raw/ ===")
    rebuild_silver(settings, storage)
    rebuild_gold(settings, storage)
    logger.info("=== Reconstrução completa finalizada com sucesso ===")


if __name__ == "__main__":
    main()