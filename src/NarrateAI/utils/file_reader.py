import os
import pypdfium2 as pdfium
from ebooklib import epub
from bs4 import BeautifulSoup
from loguru import logger

BLOCK_TAGS = ['p', 'div', 'li', 'tr', 'blockquote', 'section', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6']

class FileReader:
    def __init__(self):
        self.supported_extensions = {
            '.txt': self._read_txt,
            '.pdf': self._read_pdf,
            '.epub': self._read_epub,
            '.docx': self._read_docx,
            '.html': self._read_html,
            '.htm': self._read_html,
        }
    
    def _read_txt(self, path_to_file: str) -> str:
        logger.debug(f"Reading TXT file: {path_to_file}")
        try:
            with open(path_to_file, "r", encoding='utf-8-sig') as file:
                return file.read()
        except UnicodeDecodeError:
            # Older Windows programs save text files like this
            with open(path_to_file, "r", encoding='cp1252', errors='replace') as file:
                return file.read()

    def _read_pdf(self, path_to_file: str) -> str:
        logger.debug(f"Reading PDF file: {path_to_file}")
        with pdfium.PdfDocument(path_to_file) as pdf:
            pages = [page.get_textpage().get_text_range() for page in pdf]
        return '\n'.join(pages).replace('\r\n', '\n')

    def _html_text(self, soup: BeautifulSoup) -> str:
        # Only blocks end a line, a bold word stays inside its sentence
        for tag in soup.find_all(BLOCK_TAGS):
            tag.append('\n')
        for tag in soup.find_all('br'):
            tag.replace_with('\n')
        return soup.get_text()

    def _read_epub(self, path_to_file: str) -> str:
        logger.debug(f"Reading EPUB file: {path_to_file}")
        book = epub.read_epub(path_to_file)
        content_parts = []
        # The spine is the reading order, the file list can be in any order
        for item_id, _ in book.spine:
            item = book.get_item_with_id(item_id)
            if item is None or isinstance(item, epub.EpubNav):
                continue
            soup = BeautifulSoup(item.get_content(), 'html.parser')
            content_parts.append(self._html_text(soup.body or soup))
        return '\n'.join(content_parts)

    def _read_docx(self, path_to_file: str) -> str:
        logger.debug(f"Reading DOCX file: {path_to_file}")
        try:
            from docx import Document  # Requires `pip install python-docx`
            doc = Document(path_to_file)
            full_text_parts = []
            for para in doc.paragraphs:
                full_text_parts.append(para.text)
            return '\n'.join(full_text_parts)
        except ImportError:
            logger.error("The 'python-docx' library is required to read DOCX files. Please install it (e.g., `pip install python-docx`).")
            raise NotImplementedError("DOCX reading requires the 'python-docx' library. Please install it.")
        except Exception as e:
            logger.error(f"Error reading DOCX file '{path_to_file}': {e}", exc_info=True)
            raise ValueError(f"Could not read DOCX file '{path_to_file}'.")

    def _read_html(self, path_to_file: str) -> str:
        logger.debug(f"Reading HTML file: {path_to_file}")
        try:
            with open(path_to_file, "r", encoding='utf-8') as file:
                soup = BeautifulSoup(file, 'html.parser')
                return self._html_text(soup.body or soup)
        except Exception as e:
            logger.error(f"Error reading HTML file '{path_to_file}': {e}", exc_info=True)
            raise ValueError(f"Could not read HTML file '{path_to_file}'.")

    def read_file(self, path_to_file: str) -> str:
        if not os.path.isfile(path_to_file):
            logger.error(f"File not found: '{path_to_file}'")
            raise FileNotFoundError(f"No such file: '{path_to_file}'")

        file_extension = os.path.splitext(path_to_file)[1].lower()
        logger.info(f"Attempting to read file: '{path_to_file}' with extension '{file_extension}'")

        reader_method = self.supported_extensions.get(file_extension)

        if reader_method:
            try:
                content = reader_method(path_to_file)
                logger.info(f"Successfully read file: '{path_to_file}'")
                return content
            except NotImplementedError as nie:
                logger.error(f"{nie} for file '{path_to_file}'")
                raise nie 
            except Exception as e:
                logger.error(f"Failed to read file '{path_to_file}' with extension '{file_extension}': {e}", exc_info=True)
                raise ValueError(f"Error processing file '{os.path.basename(path_to_file)}': {e}")
        else:
            logger.warning(f"Unsupported file extension: '{file_extension}' for file '{path_to_file}'")
            supported_ext_str = ", ".join(self.supported_extensions.keys())
            raise ValueError(f"Unsupported file extension: '{file_extension}'. Supported extensions are: {supported_ext_str}")
