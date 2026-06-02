"""
合同字段抽取器 - 核心模块

使用大模型从PDF内容中提取合同关键字段
支持两种模式：
1. 文本模式：原生PDF提取的文本直接输入LLM
2. 视觉模式：扫描件转为图片输入VLM
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from loguru import logger


@dataclass
class ExtractedField:
    """抽取的字段"""
    name: str
    value: Any
    confidence: float = 0.0  # 置信度 0-1
    source: str = ""  # 来源：text/vlm/cloud


@dataclass
class ContractData:
    """合同数据结构"""
    contract_no: Optional[str] = None
    party_a: Optional[str] = None
    party_b: Optional[str] = None
    amount: Optional[float] = None
    amount_capital: Optional[str] = None
    sign_date: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    payment_terms: Optional[str] = None
    subject: Optional[str] = None
    tables: List[Dict] = field(default_factory=list)
    raw_fields: Dict[str, ExtractedField] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """转为字典"""
        return {
            "contract_no": self.contract_no,
            "party_a": self.party_a,
            "party_b": self.party_b,
            "amount": self.amount,
            "amount_capital": self.amount_capital,
            "sign_date": self.sign_date,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "payment_terms": self.payment_terms,
            "subject": self.subject,
            "tables": self.tables,
        }


class ContractExtractor:
    """合同字段抽取器"""

    # 抽取字段的Prompt模板
    EXTRACTION_PROMPT = """你是一位专业的合同文档解析助手。请从以下合同文档中提取指定字段，并以严格的JSON格式输出。

【提取字段】
- contract_no: 合同编号
- party_a: 甲方名称（全称）
- party_b: 乙方名称（全称）
- amount: 合同金额（数字格式，单位：元）
- amount_capital: 合同金额大写
- sign_date: 签订日期（YYYY-MM-DD）
- start_date: 生效日期（YYYY-MM-DD）
- end_date: 终止日期（YYYY-MM-DD）
- payment_terms: 付款条款摘要
- subject: 合同标的/项目名称

【输出要求】
1. 仅输出合法JSON，不要包含任何解释性文字
2. 金额统一转换为数字（元）
3. 日期统一格式为 YYYY-MM-DD
4. 如果字段不存在，使用 null 填充
5. 不要编造信息，不确定的字段填 null

【合同内容】
{content}

【输出JSON】"""

    def __init__(self, use_local_model: bool = True):
        """
        初始化抽取器

        Args:
            use_local_model: 是否使用本地模型（否则直接用云端）
        """
        self.use_local_model = use_local_model
        self.local_model = None
        self.local_tokenizer = None

        if use_local_model:
            self._init_local_model()

    def _init_local_model(self):
        """初始化本地模型（延迟加载）"""
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            logger.info("正在加载本地模型...")

            # 这里使用Qwen3-VL-4B INT8量化版本
            # 实际部署时需要先下载模型
            model_name = "Qwen/Qwen2-VL-4B-Instruct-AWQ"

            # 检查是否有GPU
            device = "cuda" if torch.cuda.is_available() else "cpu"
            logger.info(f"使用设备: {device}")

            if device == "cuda":
                logger.info(f"GPU: {torch.cuda.get_device_name(0)}")
                logger.info(f"显存: {torch.cuda.get_device_properties(0).total_memory / 1024**3:.1f} GB")

            # 加载模型（INT8量化）
            self.local_tokenizer = AutoTokenizer.from_pretrained(
                model_name,
                trust_remote_code=True
            )

            # 使用bitsandbytes进行INT8量化加载
            self.local_model = AutoModelForCausalLM.from_pretrained(
                model_name,
                device_map="auto",
                load_in_8bit=True,
                trust_remote_code=True
            )

            logger.info("本地模型加载完成")

        except ImportError as e:
            logger.warning(f"无法加载本地模型依赖: {e}")
            logger.warning("将使用云端API模式")
            self.use_local_model = False

        except Exception as e:
            logger.error(f"加载本地模型失败: {e}")
            logger.warning("将使用云端API模式")
            self.use_local_model = False

    def extract_from_text(self, text: str) -> ContractData:
        """
        从文本内容中抽取合同字段

        Args:
            text: PDF提取的文本内容

        Returns:
            ContractData对象
        """
        logger.info("开始从文本抽取合同字段...")

        if self.use_local_model and self.local_model is not None:
            return self._extract_with_local_model(text)
        else:
            return self._extract_with_cloud_api(text)

    def _extract_with_local_model(self, text: str) -> ContractData:
        """使用本地模型抽取"""
        import torch

        prompt = self.EXTRACTION_PROMPT.format(content=text[:8000])  # 限制长度

        messages = [{"role": "user", "content": prompt}]

        # 使用tokenizer处理输入
        inputs = self.local_tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            return_tensors="pt",
            return_dict=True
        )

        inputs = {k: v.to(self.local_model.device) for k, v in inputs.items()}

        # 生成回答
        with torch.no_grad():
            outputs = self.local_model.generate(
                **inputs,
                max_new_tokens=1024,
                temperature=0.1,  # 低温度，更确定性的输出
                do_sample=True
            )

        response = self.local_tokenizer.decode(
            outputs[0][inputs["input_ids"].shape[1]:],
            skip_special_tokens=True
        )

        return self._parse_response(response)

    def _extract_with_cloud_api(self, text: str) -> ContractData:
        """使用云端API抽取（备用方案）"""
        logger.info("使用云端API抽取...")

        # 这里接入阿里云/腾讯云/OpenAI API
        # 实际使用时需要配置API密钥

        # 简化实现：返回空数据结构
        # 实际项目中需要调用API
        return ContractData()

    def _parse_response(self, response: str) -> ContractData:
        """解析模型输出的JSON响应"""
        contract = ContractData()

        try:
            # 尝试提取JSON部分
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())

                contract.contract_no = data.get("contract_no")
                contract.party_a = data.get("party_a")
                contract.party_b = data.get("party_b")
                contract.amount = data.get("amount")
                contract.amount_capital = data.get("amount_capital")
                contract.sign_date = data.get("sign_date")
                contract.start_date = data.get("start_date")
                contract.end_date = data.get("end_date")
                contract.payment_terms = data.get("payment_terms")
                contract.subject = data.get("subject")

                # 记录每个字段的置信度（简化：有值就认为是高置信度）
                for key, value in data.items():
                    confidence = 0.9 if value is not None else 0.0
                    contract.raw_fields[key] = ExtractedField(
                        name=key,
                        value=value,
                        confidence=confidence,
                        source="local"
                    )

        except json.JSONDecodeError as e:
            logger.error(f"JSON解析失败: {e}")
            logger.debug(f"原始响应: {response}")

        return contract

    def get_confidence_score(self, contract: ContractData) -> float:
        """
        计算整体置信度分数

        基于必填字段的填充情况
        """
        required_fields = [
            contract.party_a,
            contract.party_b,
            contract.amount,
            contract.sign_date,
        ]

        filled = sum(1 for f in required_fields if f is not None)
        return filled / len(required_fields)


class CloudFallbackExtractor:
    """云端Fallback抽取器"""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key

    def extract(self, text: str) -> ContractData:
        """使用云端API抽取"""
        logger.info("使用云端Fallback抽取...")

        # 这里接入实际的云API
        # 阿里云、腾讯云、OpenAI等

        return ContractData()


if __name__ == "__main__":
    # 测试代码
    test_text = """
    合同编号：HT2024001
    甲方：北京科技有限公司
    乙方：上海贸易有限公司
    签订日期：2024年1月15日
    合同金额：￥100,000.00（壹拾万元整）
    有效期：2024年1月15日至2024年12月31日
    """

    extractor = ContractExtractor(use_local_model=False)
    result = extractor.extract_from_text(test_text)

    print("抽取结果:")
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
