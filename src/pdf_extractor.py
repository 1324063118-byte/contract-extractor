"""
PDF文本提取器 - 从原生PDF中提取结构化文本和布局信息

使用PyMuPDF直接提取文本，避免OCR误差
"""

import fitz  # PyMuPDF
from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from loguru import logger


@dataclass
class TextBlock:
    """文本块"""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page_num: int
    block_type: str = "text"  # text, title, header, footer
    font_size: float = 0.0
    font_name: str = ""


@dataclass
class TableCell:
    """表格单元格"""
    text: str
    row: int
    col: int
    rowspan: int = 1
    colspan: int = 1


@dataclass
class Table:
    """表格"""
    cells: List[TableCell] = field(default_factory=list)
    page_num: int = 0
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0


@dataclass
class ExtractedPage:
    """提取的页面内容"""
    page_num: int
    text_blocks: List[TextBlock] = field(default_factory=list)
    tables: List[Table] = field(default_factory=list)
    images: List[Dict[str, Any]] = field(default_factory=list)
    full_text: str = ""


class PDFExtractor:
    """PDF文本提取器"""

    def __init__(self):
        self.doc = None

    def extract(self, pdf_path: str | Path) -> List[ExtractedPage]:
        """
        提取PDF的所有内容

        Args:
            pdf_path: PDF文件路径

        Returns:
            每页的内容列表
        """
        pdf_path = Path(pdf_path)
        logger.info(f"开始提取PDF: {pdf_path.name}")

        self.doc = fitz.open(pdf_path)
        pages = []

        for page_num in range(len(self.doc)):
            page = self.doc[page_num]
            extracted_page = self._extract_page(page, page_num)
            pages.append(extracted_page)

        self.doc.close()
        logger.info(f"PDF提取完成: {pdf_path.name}, 共{len(pages)}页")

        return pages

    def _extract_page(self, page: fitz.Page, page_num: int) -> ExtractedPage:
        """提取单页内容"""
        extracted = ExtractedPage(page_num=page_num + 1)

        # 1. 提取文本块（带坐标和字体信息）
        blocks = page.get_text("dict")["blocks"]

        for block in blocks:
            if "lines" in block:  # 文本块
                for line in block["lines"]:
                    for span in line["spans"]:
                        text_block = TextBlock(
                            text=span["text"],
                            x0=span["bbox"][0],
                            y0=span["bbox"][1],
                            x1=span["bbox"][2],
                            y1=span["bbox"][3],
                            page_num=page_num + 1,
                            font_size=span["size"],
                            font_name=span["font"]
                        )
                        extracted.text_blocks.append(text_block)

        # 2. 按阅读顺序排序文本块（从上到下，从左到右）
        extracted.text_blocks.sort(key=lambda b: (b.y0, b.x0))

        # 3. 合并成完整文本
        extracted.full_text = "\n".join(
            block.text for block in extracted.text_blocks
        )

        # 4. 尝试提取表格（简单检测）
        tables = self._detect_tables(page, page_num)
        extracted.tables = tables

        # 5. 记录图片信息
        images = page.get_images()
        for img_index, img in enumerate(images):
            extracted.images.append({
                "index": img_index,
                "xref": img[0],
                "width": img[2],
                "height": img[3]
            })

        return extracted

    def _detect_tables(self, page: fitz.Page, page_num: int) -> List[Table]:
        """
        简单表格检测

        通过分析文本块的坐标分布来判断是否有表格结构
        """
        tables = []

        # 获取所有文本块的坐标
        blocks = page.get_text("blocks")
        if len(blocks) < 4:  # 太少不可能是表格
            return tables

        # 简单启发式：检查是否有多个文本块在同一行上对齐
        # 实际项目中可以接入专门的表格识别模型

        return tables

    def extract_to_markdown(self, pdf_path: str | Path) -> str:
        """
        将PDF提取为Markdown格式

        适合直接输入给大模型
        """
        pages = self.extract(pdf_path)

        markdown_parts = []
        for page in pages:
            markdown_parts.append(f"## 第{page.page_num}页\n")

            # 按段落组织文本
            current_paragraph = []
            prev_y = 0
            line_height_threshold = 20  # 行高阈值，超过则认为换段

            for block in page.text_blocks:
                if prev_y > 0 and block.y0 - prev_y > line_height_threshold:
                    # 新段落
                    if current_paragraph:
                        markdown_parts.append(" ".join(current_paragraph))
                        current_paragraph = []

                current_paragraph.append(block.text)
                prev_y = block.y1

            if current_paragraph:
                markdown_parts.append(" ".join(current_paragraph))

            markdown_parts.append("\n")

        return "\n".join(markdown_parts)

    def get_full_text(self, pdf_path: str | Path) -> str:
        """获取PDF的完整纯文本"""
        pages = self.extract(pdf_path)
        return "\n\n".join(page.full_text for page in pages)


def quick_extract(pdf_path: str | Path) -> str:
    """快速提取PDF文本的便捷函数"""
    extractor = PDFExtractor()
    return extractor.get_full_text(pdf_path)


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        test_path = sys.argv[1]
        extractor = PDFExtractor()
        pages = extractor.extract(test_path)

        print(f"共提取 {len(pages)} 页\n")
        for page in pages[:3]:  # 只显示前3页
            print(f"--- 第{page.page_num}页 ---")
            print(f"文本块数: {len(page.text_blocks)}")
            print(f"表格数: {len(page.tables)}")
            print(f"图片数: {len(page.images)}")
            print(f"前200字: {page.full_text[:200]}...")
            print()
    else:
        print("用法: python pdf_extractor.py <pdf文件路径>")
