import sys

from narrateai.config import Config
from narrateai.ui import launch

from loguru import logger

LOG_FILE = 'logs/narrateai.log'

def setup_logging() -> None:
    logger.remove()
    logger.add(sys.stderr, level='INFO')
    logger.add(LOG_FILE, level='INFO', rotation='5 MB', retention=5, encoding='utf-8')

def main() -> None:
    setup_logging()
    logger.info('NarrateAI starting...')
    launch(Config())

if __name__ == '__main__':
    main()
