"""
PDF分类器 - 判断PDF是原生PDF还是扫描件/图片PDF

原理：
- 原生PDF：包含可选择的文本层，直接用PyMuPDF提取文字
- 扫描件：只有图片，没有文本层，需要OCR识别
"""

import fitz  # PyMuPDF
from pathlib import Path
from typing import Tuple
from loguru import logger


class PDFClassifier:
    """PDF分类器"""

    def __init__(self, text_ratio_threshold: float = 0.1):
        """
        初始化分类器

        Args:
            text_ratio_threshold: 文本覆盖率阈值
                - 如果一页中文字区域占比 > 阈值，认为是原生PDF
                - 默认0.1（10%），可以根据实际情况调整
        """
        self.text_ratio_threshold = text_ratio_threshold

    def classify(self, pdf_path: str | Path) -> Tuple[str, dict]:
        """
        判断PDF类型

        Args:
            pdf_path: PDF文件路径

        Returns:
            (pdf_type, details)
            pdf_type: "native"(原生PDF) 或 "scanned"(扫描件)
            details: 详细信息字典
        """
        pdf_path = Path(pdf_path)

        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF文件不存在: {pdf_path}")

        logger.info(f"正在分析PDF: {pdf_path.name}")

        doc = fitz.open(pdf_path)
        total_pages = len(doc)

        native_pages = 0
        scanned_pages = 0
        page_details = []

        for page_num in range(total_pages):
            page = doc[page_num]

            # 方法1：检查是否有文本块
            text_blocks = page.get_text("blocks")
            has_text = len(text_blocks) > 0

            # 方法2：计算文本覆盖率
            text_area = 0
            total_area = page.rect.width * page.rect.height

            for block in text_blocks:
                if len(block) >= 5:  # 文本块格式: (x0, y0, x1, y1, text, ...)
                    x0, y0, x1, y1 = block[0], block[1], block[2], block[3]
                    block_area = (x1 - x0) * (y1 - y0)
                    text_area += block_area

            text_ratio = text_area / total_area if total_area > 0 else 0

            # 方法3：检查图片数量
            images = page.get_images()
            has_images = len(images) > 0

            # 综合判断
            is_native = has_text and text_ratio > self.text_ratio_threshold

            if is_native:
                native_pages += 1
            else:
                scanned_pages += 1

            page_details.append({
                "page_num": page_num + 1,
                "has_text": has_text,
                "text_ratio": round(text_ratio, 4),
                "has_images": has_images,
                "image_count": len(images),
                "type": "native" if is_native else "scanned"
            })

        doc.close()

        # 整体判断：超过50%的页是原生，就认为是原生PDF
        native_ratio = native_pages / total_pages if total_pages > 0 else 0
        pdf_type = "native" if native_ratio >= 0.5 else "scanned"

        result = {
            "pdf_type": pdf_type,
            "total_pages": total_pages,
            "native_pages": native_pages,
            "scanned_pages": scanned_pages,
            "native_ratio": round(native_ratio, 4),
            "page_details": page_details
        }

        logger.info(
            f"PDF分析完成: {pdf_path.name} -> {pdf_type} "
            f"({native_pages}/{total_pages}页为原生)"
        )

        return pdf_type, result


def classify_pdf(pdf_path: str | Path) -> str:
    """快速分类PDF的便捷函数"""
    classifier = PDFClassifier()
    pdf_type, _ = classifier.classify(pdf_path)
    return pdf_type


if __name__ == "__main__":
    # 测试代码
    import sys

    if len(sys.argv) > 1:
        test_path = sys.argv[1]
        classifier = PDFClassifier()
        pdf_type, details = classifier.classify(test_path)
        print(f"\nPDF类型: {pdf_type}")
        print(f"总页数: {details['total_pages']}")
        print(f"原生页数: {details['native_pages']}")
        print(f"扫描页数: {details['scanned_pages']}")
        print(f"原生比例: {details['native_ratio']:.2%}")
    else:
        print("用法: python pdf_classifier.py <pdf文件路径>")
