"""
合同抽取流水线 - 主流程编排

完整流程：
1. PDF分类（原生/扫描件）
2. 内容提取（文本/图片）
3. 字段抽取（本地模型/云端Fallback）
4. 后处理校验
5. 输出结果
"""

import json
import sys
from pathlib import Path
from typing import Dict, List, Optional
from dataclasses import dataclass, field
from loguru import logger

# 导入各模块
from pdf_classifier import PDFClassifier, classify_pdf
from pdf_extractor import PDFExtractor, quick_extract
from contract_extractor import ContractExtractor, ContractData
from validator import ContractValidator, ValidationResult


@dataclass
class PipelineResult:
    """流水线处理结果"""
    success: bool = True
    pdf_type: str = ""  # native / scanned
    contract_data: Optional[ContractData] = None
    validation: Optional[ValidationResult] = None
    error_message: str = ""
    processing_log: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        """转为字典输出"""
        return {
            "success": self.success,
            "pdf_type": self.pdf_type,
            "contract_data": self.contract_data.to_dict() if self.contract_data else None,
            "validation": {
                "is_valid": self.validation.is_valid if self.validation else False,
                "errors": [
                    {"field": e.field, "message": e.message}
                    for e in (self.validation.errors if self.validation else [])
                ],
                "warnings": [
                    {"field": w.field, "message": w.message}
                    for w in (self.validation.warnings if self.validation else [])
                ],
            } if self.validation else None,
            "error_message": self.error_message,
        }


class ContractExtractionPipeline:
    """合同抽取流水线"""

    def __init__(
        self,
        use_local_model: bool = True,
        confidence_threshold: float = 0.7,
        text_ratio_threshold: float = 0.1
    ):
        """
        初始化流水线

        Args:
            use_local_model: 是否使用本地模型
            confidence_threshold: 置信度阈值
            text_ratio_threshold: PDF文本覆盖率阈值
        """
        self.classifier = PDFClassifier(text_ratio_threshold=text_ratio_threshold)
        self.extractor = PDFExtractor()
        self.extractor_vlm = ContractExtractor(use_local_model=use_local_model)
        self.validator = ContractValidator()
        self.confidence_threshold = confidence_threshold

        logger.info("流水线初始化完成")
        logger.info(f"本地模型: {'启用' if use_local_model else '禁用'}")
        logger.info(f"置信度阈值: {confidence_threshold}")

    def process(self, pdf_path: str | Path) -> PipelineResult:
        """
        处理单个PDF合同

        Args:
            pdf_path: PDF文件路径

        Returns:
            PipelineResult
        """
        result = PipelineResult()
        pdf_path = Path(pdf_path)

        logger.info(f"{'='*50}")
        logger.info(f"开始处理: {pdf_path.name}")
        logger.info(f"{'='*50}")

        try:
            # Step 1: PDF分类
            logger.info("[Step 1/5] PDF分类...")
            pdf_type, classify_details = self.classifier.classify(pdf_path)
            result.pdf_type = pdf_type
            logger.info(f"PDF类型: {pdf_type}")

            # Step 2: 内容提取
            logger.info("[Step 2/5] 内容提取...")

            if pdf_type == "native":
                # 原生PDF：提取文本
                pages = self.extractor.extract(pdf_path)
                full_text = "\n\n".join(page.full_text for page in pages)
                logger.info(f"提取文本长度: {len(full_text)} 字符")

                # Step 3: 字段抽取（文本模式）
                logger.info("[Step 3/5] 字段抽取（文本模式）...")
                contract_data = self.extractor_vlm.extract_from_text(full_text)

            else:
                # 扫描件：转为图片，用VLM抽取
                logger.info("[Step 3/5] 字段抽取（视觉模式）...")
                # TODO: 实现图片转VLM抽取
                contract_data = ContractData()
                result.processing_log.append("扫描件处理待实现")

            result.contract_data = contract_data

            # 计算置信度
            confidence = self.extractor_vlm.get_confidence_score(contract_data)
            logger.info(f"抽取置信度: {confidence:.2%}")

            # Step 4: 后处理校验
            logger.info("[Step 4/5] 后处理校验...")
            validation = self.validator.validate(contract_data.to_dict())
            result.validation = validation

            if validation.is_valid:
                logger.info("校验通过")
            else:
                logger.warning(f"校验未通过: {len(validation.errors)}个错误")

            # Step 5: 判断是否需要云端Fallback
            logger.info("[Step 5/5] 判断Fallback...")

            need_fallback = False

            # 条件1：置信度低于阈值
            if confidence < self.confidence_threshold:
                logger.warning(f"置信度({confidence:.2%})低于阈值({self.confidence_threshold:.0%})，需要Fallback")
                need_fallback = True

            # 条件2：校验有错误
            if validation.errors:
                logger.warning("校验发现错误，建议Fallback")
                need_fallback = True

            # 条件3：必填字段缺失
            if not contract_data.party_a or not contract_data.party_b:
                logger.warning("关键字段缺失，需要Fallback")
                need_fallback = True

            if need_fallback:
                result.processing_log.append("触发云端Fallback")
                # TODO: 调用云端API
                logger.info("已标记需要云端Fallback处理")

            logger.info(f"处理完成: {pdf_path.name}")

        except Exception as e:
            result.success = False
            result.error_message = str(e)
            logger.error(f"处理失败: {e}")
            import traceback
            logger.debug(traceback.format_exc())

        return result

    def process_batch(
        self,
        pdf_dir: str | Path,
        output_dir: str | Path,
        pattern: str = "*.pdf"
    ) -> List[PipelineResult]:
        """
        批量处理PDF

        Args:
            pdf_dir: PDF文件目录
            output_dir: 输出目录
            pattern: 文件匹配模式

        Returns:
            处理结果列表
        """
        pdf_dir = Path(pdf_dir)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        pdf_files = list(pdf_dir.glob(pattern))
        logger.info(f"找到 {len(pdf_files)} 个PDF文件")

        results = []
        for pdf_file in pdf_files:
            result = self.process(pdf_file)
            results.append(result)

            # 保存结果
            output_file = output_dir / f"{pdf_file.stem}_result.json"
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)

            logger.info(f"结果已保存: {output_file}")

        # 生成汇总报告
        self._generate_summary(results, output_dir)

        return results

    def _generate_summary(self, results: List[PipelineResult], output_dir: Path):
        """生成处理汇总报告"""
        summary = {
            "total": len(results),
            "success": sum(1 for r in results if r.success),
            "failed": sum(1 for r in results if not r.success),
            "native_pdf": sum(1 for r in results if r.pdf_type == "native"),
            "scanned_pdf": sum(1 for r in results if r.pdf_type == "scanned"),
            "need_fallback": sum(1 for r in results if "Fallback" in str(r.processing_log)),
            "validation_passed": sum(
                1 for r in results
                if r.validation and r.validation.is_valid
            ),
        }

        summary_file = output_dir / "summary.json"
        with open(summary_file, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        logger.info(f"汇总报告已生成: {summary_file}")
        logger.info(f"处理结果: {summary['success']}/{summary['total']} 成功")


def main():
    """命令行入口"""
    if len(sys.argv) < 2:
        print("用法:")
        print("  单文件: python pipeline.py <pdf文件>")
        print("  批量:   python pipeline.py <pdf目录> <输出目录>")
        sys.exit(1)

    input_path = Path(sys.argv[1])

    # 配置日志
    logger.remove()
    logger.add(sys.stderr, level="INFO")
    logger.add(
        "contract_extraction.log",
        rotation="10 MB",
        level="DEBUG"
    )

    pipeline = ContractExtractionPipeline(use_local_model=False)

    if input_path.is_file():
        # 单文件处理
        result = pipeline.process(input_path)
        print("\n" + "="*50)
        print("处理结果:")
        print("="*50)
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))

    elif input_path.is_dir():
        # 批量处理
        output_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("output")
        pipeline.process_batch(input_path, output_dir)

    else:
        print(f"路径不存在: {input_path}")
        sys.exit(1)


if __name__ == "__main__":
    main()
