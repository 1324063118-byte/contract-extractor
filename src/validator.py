"""
后处理校验模块 - 验证抽取结果的合理性

校验规则：
1. 金额校验：大小写一致性、数值合理性
2. 日期校验：格式统一、逻辑关系
3. 必填字段校验
4. 表格完整性校验
"""

import re
from datetime import datetime
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field
from loguru import logger


@dataclass
class ValidationError:
    """校验错误"""
    field: str
    message: str
    severity: str = "warning"  # error, warning, info


@dataclass
class ValidationResult:
    """校验结果"""
    is_valid: bool = True
    errors: List[ValidationError] = field(default_factory=list)
    warnings: List[ValidationError] = field(default_factory=list)

    def add_error(self, field: str, message: str):
        self.errors.append(ValidationError(field, message, "error"))
        self.is_valid = False

    def add_warning(self, field: str, message: str):
        self.warnings.append(ValidationError(field, message, "warning"))


class AmountValidator:
    """金额校验器"""

    # 中文大写数字映射
    CN_NUMBERS = {
        '零': 0, '壹': 1, '贰': 2, '叁': 3, '肆': 4,
        '伍': 5, '陆': 6, '柒': 7, '捌': 8, '玖': 9,
        '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
        '六': 6, '七': 7, '八': 8, '九': 9, '两': 2,
    }

    CN_UNITS = {
        '拾': 10, '佰': 100, '仟': 1000,
        '万': 10000, '亿': 100000000,
        '十': 10, '百': 100, '千': 1000,
    }

    def validate(self, amount: Optional[float], amount_capital: Optional[str]) -> ValidationResult:
        """
        校验金额

        Args:
            amount: 数字金额（元）
            amount_capital: 中文大写金额

        Returns:
            ValidationResult
        """
        result = ValidationResult()

        if amount is None and amount_capital is None:
            result.add_error("amount", "金额和金额大写均为空")
            return result

        # 校验数字金额合理性
        if amount is not None:
            if amount < 0:
                result.add_error("amount", f"金额不能为负数: {amount}")
            elif amount > 10_000_000_000:
                result.add_warning("amount", f"金额异常大: {amount}，请人工复核")
            elif amount == 0:
                result.add_warning("amount", "金额为0，请确认")

        # 校验大小写一致性
        if amount is not None and amount_capital:
            converted = self._capital_to_number(amount_capital)
            if converted is not None and abs(converted - amount) > 0.01:
                result.add_error(
                    "amount",
                    f"金额大小写不一致: 数字={amount}, 大写转换={converted}"
                )

        # 校验大写格式
        if amount_capital:
            if not self._is_valid_capital(amount_capital):
                result.add_warning("amount_capital", f"大写金额格式可能不规范: {amount_capital}")

        return result

    def _capital_to_number(self, capital: str) -> Optional[float]:
        """将中文大写金额转换为数字（简化版）"""
        try:
            # 移除"元"、"整"等后缀
            capital = capital.replace('元', '').replace('整', '').replace('正', '')

            # 简单匹配：提取所有数字和单位
            # 完整实现需要更复杂的解析逻辑
            # 这里提供一个简化的启发式方法

            result = 0
            current = 0
            i = 0

            while i < len(capital):
                char = capital[i]

                if char in self.CN_NUMBERS:
                    num = self.CN_NUMBERS[char]
                    if i + 1 < len(capital) and capital[i + 1] in self.CN_UNITS:
                        unit = self.CN_UNITS[capital[i + 1]]
                        current += num * unit
                        i += 2
                    else:
                        current += num
                        i += 1
                elif char in self.CN_UNITS:
                    if current == 0:
                        current = 1
                    current *= self.CN_UNITS[char]
                    result += current
                    current = 0
                    i += 1
                else:
                    i += 1

            return result + current

        except Exception as e:
            logger.warning(f"大写金额转换失败: {capital}, 错误: {e}")
            return None

    def _is_valid_capital(self, capital: str) -> bool:
        """检查大写金额格式是否基本合法"""
        # 应该包含中文大写数字
        has_cn_num = any(c in self.CN_NUMBERS for c in capital)
        # 应该以"元"结尾（或包含）
        has_yuan = '元' in capital
        return has_cn_num and has_yuan


class DateValidator:
    """日期校验器"""

    DATE_PATTERNS = [
        r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})',
        r'(\d{4})(\d{2})(\d{2})',
    ]

    def validate(
        self,
        sign_date: Optional[str],
        start_date: Optional[str],
        end_date: Optional[str]
    ) -> ValidationResult:
        """
        校验日期

        Args:
            sign_date: 签订日期
            start_date: 生效日期
            end_date: 终止日期

        Returns:
            ValidationResult
        """
        result = ValidationResult()

        dates = {
            "sign_date": sign_date,
            "start_date": start_date,
            "end_date": end_date,
        }

        parsed_dates = {}

        # 解析每个日期
        for field_name, date_str in dates.items():
            if date_str is None:
                continue

            parsed = self._parse_date(date_str)
            if parsed is None:
                result.add_warning(field_name, f"日期格式无法识别: {date_str}")
            else:
                parsed_dates[field_name] = parsed

        # 校验日期逻辑关系
        if "start_date" in parsed_dates and "end_date" in parsed_dates:
            if parsed_dates["start_date"] > parsed_dates["end_date"]:
                result.add_error(
                    "date_logic",
                    f"生效日期({start_date})晚于终止日期({end_date})"
                )

        if "sign_date" in parsed_dates and "start_date" in parsed_dates:
            # 签订日期通常应该 <= 生效日期
            if parsed_dates["sign_date"] > parsed_dates["start_date"]:
                result.add_warning(
                    "date_logic",
                    f"签订日期({sign_date})晚于生效日期({start_date})，请确认"
                )

        # 检查日期是否在合理范围内
        today = datetime.now()
        for field_name, parsed in parsed_dates.items():
            if parsed.year < 2000:
                result.add_warning(field_name, f"日期年份较早: {dates[field_name]}")
            if parsed > today.replace(year=today.year + 10):
                result.add_warning(field_name, f"日期超过10年后: {dates[field_name]}")

        return result

    def _parse_date(self, date_str: str) -> Optional[datetime]:
        """解析日期字符串"""
        date_str = date_str.strip()

        # 尝试标准格式
        formats = [
            "%Y-%m-%d",
            "%Y/%m/%d",
            "%Y年%m月%d日",
            "%Y%m%d",
        ]

        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue

        # 尝试正则匹配
        for pattern in self.DATE_PATTERNS:
            match = re.match(pattern, date_str)
            if match:
                year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
                try:
                    return datetime(year, month, day)
                except ValueError:
                    continue

        return None


class RequiredFieldValidator:
    """必填字段校验器"""

    REQUIRED_FIELDS = ["party_a", "party_b", "amount", "sign_date"]

    def validate(self, data: Dict) -> ValidationResult:
        """
        校验必填字段

        Args:
            data: 合同数据字典

        Returns:
            ValidationResult
        """
        result = ValidationResult()

        for field in self.REQUIRED_FIELDS:
            if field not in data or data[field] is None:
                result.add_error(field, f"必填字段缺失: {field}")

        # 校验字段长度合理性
        if data.get("party_a") and len(str(data["party_a"])) < 2:
            result.add_warning("party_a", f"甲方名称过短: {data['party_a']}")

        if data.get("party_b") and len(str(data["party_b"])) < 2:
            result.add_warning("party_b", f"乙方名称过短: {data['party_b']}")

        return result


class ContractValidator:
    """合同数据综合校验器"""

    def __init__(self):
        self.amount_validator = AmountValidator()
        self.date_validator = DateValidator()
        self.required_validator = RequiredFieldValidator()

    def validate(self, contract_data: Dict) -> ValidationResult:
        """
        综合校验合同数据

        Args:
            contract_data: 合同数据字典

        Returns:
            ValidationResult
        """
        logger.info("开始校验合同数据...")

        result = ValidationResult()

        # 1. 必填字段校验
        required_result = self.required_validator.validate(contract_data)
        result.errors.extend(required_result.errors)
        result.warnings.extend(required_result.warnings)
        if required_result.errors:
            result.is_valid = False

        # 2. 金额校验
        amount_result = self.amount_validator.validate(
            contract_data.get("amount"),
            contract_data.get("amount_capital")
        )
        result.errors.extend(amount_result.errors)
        result.warnings.extend(amount_result.warnings)
        if amount_result.errors:
            result.is_valid = False

        # 3. 日期校验
        date_result = self.date_validator.validate(
            contract_data.get("sign_date"),
            contract_data.get("start_date"),
            contract_data.get("end_date")
        )
        result.errors.extend(date_result.errors)
        result.warnings.extend(date_result.warnings)
        if date_result.errors:
            result.is_valid = False

        # 4. 表格完整性校验
        tables = contract_data.get("tables", [])
        for i, table in enumerate(tables):
            if not table.get("headers"):
                result.add_warning(f"table_{i}", f"表格{i+1}缺少表头")

        logger.info(
            f"校验完成: {len(result.errors)}个错误, {len(result.warnings)}个警告"
        )

        return result


if __name__ == "__main__":
    # 测试
    test_data = {
        "contract_no": "HT2024001",
        "party_a": "北京科技有限公司",
        "party_b": "上海贸易有限公司",
        "amount": 100000.0,
        "amount_capital": "壹拾万元整",
        "sign_date": "2024-01-15",
        "start_date": "2024-01-15",
        "end_date": "2024-12-31",
        "payment_terms": "分期付款",
        "tables": []
    }

    validator = ContractValidator()
    result = validator.validate(test_data)

    print(f"校验结果: {'通过' if result.is_valid else '未通过'}")
    print(f"错误数: {len(result.errors)}")
    for error in result.errors:
        print(f"  [错误] {error.field}: {error.message}")
    print(f"警告数: {len(result.warnings)}")
    for warning in result.warnings:
        print(f"  [警告] {warning.field}: {warning.message}")
