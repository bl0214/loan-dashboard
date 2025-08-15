# app.py - AI家庭财务仪表盘（已修复乱码和类型错误）
# 部署于 Streamlit Cloud

import streamlit as st
import matplotlib.pyplot as plt
import pandas as pd
import math
import numpy as np
import requests
import json
import io
import time
from fpdf import FPDF
from datetime import datetime
import matplotlib
import warnings
import platform

# 忽略特定警告
warnings.filterwarnings("ignore", category=UserWarning, module="matplotlib")

# ------------------ 解决 Matplotlib 中文显示问题 ------------------
import matplotlib.font_manager as fm
system = platform.system()
try:
    if system == "Darwin":  # macOS
        mac_fonts = ['PingFang SC', 'Heiti SC', 'STHeiti', 'Arial Unicode MS', 'SimSun', 'Microsoft YaHei']
        available_fonts = [f for f in mac_fonts if any(f in font.name for font in fm.fontManager.ttflist)]
        if available_fonts:
            plt.rcParams['font.sans-serif'] = available_fonts
            plt.rcParams['axes.unicode_minus'] = False
            print(f"✅ 成功设置macOS中文字体: {available_fonts[0]}")
        else:
            plt.rcParams['font.sans-serif'] = ['DejaVu Sans', 'sans-serif']
            print("ℹ️ 使用默认字体，图表可能显示英文")
    else:  # Linux/Windows
        plt.rcParams['font.sans-serif'] = [
            'SimHei', 'Microsoft YaHei', 'WenQuanYi Micro Hei', 'DejaVu Sans', 'sans-serif'
        ]
        plt.rcParams['axes.unicode_minus'] = False
        print("✅ 成功设置中文字体")
except Exception as e:
    print(f"⚠️ 字体设置失败: {str(e)}")
    plt.rcParams['font.sans-serif'] = ['DejaVu Sans', 'sans-serif']

# ------------------ 工具函数 ------------------

def calculate_monthly_payment(principal, annual_rate, term_months):
    """计算等额本息月供"""
    r = annual_rate / 12
    if r == 0:
        return principal / term_months
    return principal * (r * (1 + r)**term_months) / ((1 + r)**term_months - 1)

def calculate_total_interest(principal, annual_rate, months):
    """计算总利息"""
    if annual_rate == 0:
        return 0
    monthly_payment = calculate_monthly_payment(principal, annual_rate, months)
    total_payment = monthly_payment * months
    return total_payment - principal

def calculate_n_periods_from_payment(principal, annual_rate, monthly_payment):
    """根据本金、利率和月供计算剩余期数"""
    r = annual_rate / 12
    if r == 0:
        return principal / monthly_payment
    interest_part = principal * r
    if monthly_payment <= interest_part:
        return float('inf')
    ratio = monthly_payment / (monthly_payment - principal * r)
    if ratio <= 1:
        return float('inf')
    n = math.log(ratio) / math.log(1 + r)
    return n

def simulate_prepayment(loan_principal, loan_rate, loan_term, initial_prepayment_month, initial_prepayment,
                        prepayment_amount, prepayment_frequency, reduction_method="shorten_term"):
    """模拟提前还款过程"""
    if loan_principal <= 0:
        return [(0, 0)], 0, 0, 0

    monthly_payment = calculate_monthly_payment(loan_principal, loan_rate, loan_term)
    current_principal = loan_principal
    current_month = 0
    history = [(0, float(current_principal))]
    total_interest = 0.0
    
    # 确保初始提前还款月份不超过贷款期限
    initial_prepayment_month = min(initial_prepayment_month, loan_term)

    while current_principal > 1e-3 and current_month < loan_term * 2:  # 防止无限循环
        current_month += 1
        interest = current_principal * loan_rate / 12
        
        # 确保月供至少能覆盖利息
        actual_payment = max(monthly_payment, interest + 1)
        principal_part = actual_payment - interest
        
        # 如果剩余本金很少，直接还清
        if principal_part >= current_principal:
            total_interest += interest
            current_principal = 0
            history.append((current_month, 0.0))
            break
            
        total_interest += interest
        current_principal -= principal_part

        if current_principal <= 1e-3:
            current_principal = 0
            history.append((current_month, 0.0))
            break

        # 检查是否提前还款
        do_prepayment = False
        prepay_amt = 0

        if current_month == initial_prepayment_month:
            prepay_amt = initial_prepayment
            do_prepayment = True
        elif prepayment_frequency == "yearly" and current_month > initial_prepayment_month:
            if (current_month - initial_prepayment_month) % 12 == 0:
                prepay_amt = prepayment_amount
                do_prepayment = True
        elif prepayment_frequency == "monthly" and current_month >= initial_prepayment_month:
            prepay_amt = prepayment_amount
            do_prepayment = True
        elif prepayment_frequency == "仅一次" and current_month == initial_prepayment_month:
            prepay_amt = initial_prepayment
            do_prepayment = True

        if do_prepayment and current_principal > 1e-3:
            prepay_amt = min(prepay_amt, current_principal)
            current_principal -= prepay_amt

            if reduction_method == "shorten_term":
                if current_principal > 1e-3:
                    new_periods = calculate_n_periods_from_payment(current_principal, loan_rate, monthly_payment)
                    if new_periods != float('inf'):
                        # 重新计算剩余期限，但不超过原贷款期限
                        remaining_months = max(1, int(new_periods))
                    else:
                        # 如果计算失败，使用当前剩余期限
                        remaining_months = loan_term - current_month
            else:  # reduce_payment - 减少月供
                remaining_original_periods = loan_term - current_month
                if remaining_original_periods > 0 and current_principal > 1e-3:
                    monthly_payment = calculate_monthly_payment(current_principal, loan_rate, remaining_original_periods)
                else:
                    # 如果剩余期限很短，直接还清
                    monthly_payment = current_principal + interest

        history.append((current_month, float(current_principal)))
        
        # 防止无限循环
        if current_month >= loan_term * 2:
            break

    return history, current_month, total_interest, monthly_payment


# ------------------ 数据清洗工具 ------------------
def clean_numeric_data(data):
    """清洗数据，确保是数值类型"""
    if isinstance(data, (int, float)):
        return float(data)
    elif isinstance(data, str):
        try:
            return float(data.replace(',', ''))
        except:
            return 0.0
    elif isinstance(data, (list, tuple)):
        return [clean_numeric_data(x) for x in data]
    elif isinstance(data, pd.Series):
        return pd.to_numeric(data, errors='coerce').fillna(0.0)
    elif isinstance(data, pd.DataFrame):
        for col in data.columns:
            if data[col].dtype == object:
                data[col] = pd.to_numeric(data[col], errors='coerce').fillna(0.0)
        return data
    return 0.0


def prepare_plot_data(months, balances):
    """准备绘图数据，确保是数值类型且无NaN"""
    # 转换为DataFrame
    df = pd.DataFrame({
        'month': clean_numeric_data(months),
        'balance': clean_numeric_data(balances)
    })
    
    # 确保数值类型
    df['month'] = pd.to_numeric(df['month'], errors='coerce')
    df['balance'] = pd.to_numeric(df['balance'], errors='coerce')
    
    # 清理无效值
    df = df.dropna(subset=['month', 'balance'])
    df = df[df['balance'] >= 0]  # 移除负值
    df = df[np.isfinite(df['balance'])]  # 移除Inf
    
    # 按月份排序
    df = df.sort_values('month').reset_index(drop=True)
    
    return df


# ------------------ PDF 报告生成器 ------------------
class PDF(FPDF):
    def __init__(self):
        super().__init__()
        self.has_simhei = False
        self.has_dejavu = False
        self.is_unicode = False

        # 尝试加载 SimHei 字体（Windows/Linux）
        try:
            # 使用现代方式加载字体，移除 uni=True
            self.add_font('SimHei', fname='simhei.ttf', uni=True)
            self.set_font('SimHei', size=12)
            self.has_simhei = True
            self.is_unicode = True
        except FileNotFoundError:
            st.warning("⚠️ 未找到SimHei字体文件，尝试使用内置DejaVu字体")
            try:
                # 使用 DejaVuSans.ttf，支持 Unicode
                self.add_font('DejaVu', fname='DejaVuSans.ttf', uni=True)
                self.set_font('DejaVu', size=12)
                self.has_dejavu = True
                self.is_unicode = True
            except FileNotFoundError:
                st.warning("⚠️ 未找到DejaVu字体文件，改用英文报告")
                # 回退到 helvetica，但设置为非 Unicode 模式
                self.set_font('helvetica', size=12)
                self.is_unicode = False

    def header(self):
        self.set_font('helvetica', 'B', 16)
        self.cell(0, 10, 'Family Financial Report', align='C')
        self.ln(15)

    def footer(self):
        self.set_y(-15)
        self.set_font('helvetica', 'I', 8)
        self.cell(0, 10, f'Page {self.page_no()}', align='C')

    def add_title(self, title):
        self.set_font('helvetica', 'B', 14)
        self.cell(0, 10, title, ln=True)

    def add_text(self, text):
        self.set_font('helvetica', '', 12)
        # 移除中文，使用英文
        text = text.encode('ascii', 'ignore').decode('ascii')
        self.multi_cell(0, 8, text)
        self.ln(5)

    def add_image(self, img, w=180):
        self.image(img, x=10, w=w)
        self.ln(10)


def generate_pdf_report(data_dict, figs):
    """生成PDF报告"""
    pdf = PDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # Cover
    pdf.add_title("Family Financial Report")
    pdf.add_text(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    pdf.add_text("This report is based on your loan and financial data for reference.")
    pdf.ln(10)

    # 更新PDF报告中的单位
    pdf.add_title("1. Loan Information")
    loan_info = (
        f"Total Loan: {data_dict['total_loan']:,.1f} 万CNY\n"
        f"Term: {data_dict['term_years']} years\n"
        f"Interest Rate: {data_dict['rate']*100:.2f}%\n"
        f"Initial Payment: {data_dict['initial_payment']:.2f} 万CNY\n"
        f"Prepayment Strategy: {data_dict['prepayment_strategy']}\n"
        f"Payoff Time: {data_dict['final_month']} months ({data_dict['final_month']//12} years {data_dict['final_month']%12} months)\n"
        f"Total Interest: {data_dict['total_interest']:,.1f} 万CNY"
    )
    pdf.add_text(loan_info)

    # Charts
    for title, fig in figs.items():
        pdf.add_title(f"2. {title}")
        img_buffer = io.BytesIO()
        fig.savefig(img_buffer, format='png', bbox_inches='tight')
        img_buffer.seek(0)
        pdf.add_image(img_buffer)
        plt.close(fig)

    # AI Advice
    if "ai_advice" in data_dict:
        pdf.add_title("3. AI Financial Advice")
        pdf.add_text(data_dict["ai_advice"])

    # Family Finance
    if "monthly_income" in data_dict:
        pdf.add_title("4. Family Budget Overview")
        budget = (
            f"Monthly Income: {data_dict['monthly_income']:,.0f} CNY\n"
            f"Monthly Expense: {data_dict['monthly_expense']:,.0f} CNY\n"
            f"Monthly Savings: {data_dict['monthly_savings']:,.0f} CNY\n"
            f"Emergency Fund: {data_dict['emergency_fund']:,.0f} CNY\n"
            f"Net Worth: {data_dict['net_worth']:,.0f} CNY"
        )
        pdf.add_text(budget)

    return bytes(pdf.output(dest='S'))


# ------------------ 调用 Qwen 大模型获取 AI 建议 ------------------

def get_ai_financial_advice(user_data):
    """获取AI财务建议 - 支持Streamlit Cloud环境变量"""
    import os
    
    # 优先使用Streamlit Cloud环境变量
    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
    
    # 本地调试备用密钥（仅在环境变量未设置时使用）
    if not api_key:
        api_key = "sk-e36a5ea6ef7e430d91ea68ba5e44f84a"  # 本地调试用
        
    url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"

    # 构建提示词
    prepayment_strategy = f"提前还款：{user_data.get('prepayment_strategy', '无')}"
    final_month = user_data.get('final_month', 0)
    total_interest = user_data.get('total_interest', 0)
    monthly_income = user_data.get('monthly_income', 0)
    monthly_expense = user_data.get('monthly_expense', 0)
    monthly_savings = user_data.get('monthly_savings', 0)
    emergency_fund = user_data.get('emergency_fund', 0)
    invest_return = user_data.get('invest_return', 0) * 100

    prompt = f"""你是一位专业的家庭财务规划师，请根据以下信息给出3条具体建议：

【贷款信息】
- 贷款总额：{user_data.get('total_loan', 0):,.0f}元
- 贷款期限：{user_data.get('term_years', 0)}年
- 提前还款策略：{prepayment_strategy}
- 预计还清时间：{final_month//12}年{final_month%12}个月
- 总利息支出：{total_interest:,.0f}元

【收支状况】
- 月收入：{monthly_income:,.0f}元
- 月支出：{monthly_expense:,.0f}元
- 月结余：{monthly_savings:,.0f}元
- 储蓄率：{(monthly_savings/monthly_income*100) if monthly_income>0 else 0:.1f}%

【资产状况】
- 应急基金：{emergency_fund:,.0f}元
- 投资收益率：{invest_return:.1f}%

请提供以下3条建议：
1. 当前提前还款策略优化建议（缩短年限 vs 减少月供）
2. 应急基金充足性评估及储蓄建议
3. 闲钱投资 vs 提前还款的优先级分析

要求：语言亲切易懂，建议具体可操作，总字数不超过200字。"""

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": "qwen3-235b-a22b-thinking-2507",
        "input": {"messages": [{"role": "user", "content": prompt}]},
        "parameters": {
            "result_format": "message",
            "temperature": 0.7,
            "enable_thinking": True,
            "thinking_budget": 2048
        }
    }

    try:
        # 无论是否使用环境变量或本地密钥，都调用真实API
        response = requests.post(url, headers=headers, json=payload, timeout=120)
        if response.status_code == 200:
            response_data = response.json()
            # 处理message格式的响应
            if "output" in response_data and "choices" in response_data["output"]:
                return response_data["output"]["choices"][0]["message"]["content"]
            elif "output" in response_data and "text" in response_data["output"]:
                # 兼容旧的text格式
                return response_data["output"]["text"]
            else:
                return "❌ 响应格式错误：无法解析AI回复内容"
        else:
            return f"❌ API错误：{response.status_code} - {response.text}"
    except Exception as e:
        return f"❌ 请求失败：{str(e)}"

# ------------------ Streamlit 主界面 ------------------

st.set_page_config(page_title="AI家庭财务仪表盘", layout="wide")
st.title("🏠 AI家庭财务仪表盘 + 贷款优化")

tab1, tab2 = st.tabs(["📊 贷款模拟", "📈 家庭财务"])

# ------------------ 贷款模拟主逻辑修复 ------------------
with tab1:
    st.header("🏦 贷款与提前还款模拟")

    with st.sidebar:
        st.subheader("📝 贷款设置")
        loan_type = st.radio("贷款类型", ["纯商贷", "公积金+商贷"])

        if loan_type == "纯商贷":
            total_loan = st.number_input("商业贷款总额（万元）", min_value=0.0, value=68.0, step=0.1) * 10000
            
            st.write("**商贷利率设置**")
            use_pure_slider = st.checkbox("使用滑块选择商贷利率", value=True, key="pure_slider")
            if use_pure_slider:
                commercial_rate = st.slider("商贷年利率（%）", 1.0, 10.0, 3.0, key="c1") / 100
            else:
                commercial_rate = st.number_input("商贷年利率（%）", min_value=0.0, max_value=20.0, value=3.0, step=0.01, key="c4") / 100
            
            fund_loan = 0
            fund_rate = 0
            commercial_loan = total_loan
        else:
            fund_loan = st.number_input("公积金贷款（万元）", min_value=0.0, value=30.0, step=0.1) * 10000
            
            st.write("**公积金利率设置**")
            use_fund_slider = st.checkbox("使用滑块选择公积金利率", value=True, key="fund_slider")
            if use_fund_slider:
                fund_rate = st.slider("公积金年利率（%）", 1.0, 5.0, 3.25, key="f1") / 100
            else:
                fund_rate = st.number_input("公积金年利率（%）", min_value=0.0, max_value=20.0, value=3.25, step=0.01, key="f2") / 100
            
            commercial_loan = st.number_input("商业贷款（万元）", min_value=0.0, value=38.0, step=0.1) * 10000
            
            st.write("**商贷利率设置**")
            use_com_slider = st.checkbox("使用滑块选择商贷利率", value=True, key="com_slider")
            if use_com_slider:
                commercial_rate = st.slider("商贷年利率（%）", 1.0, 10.0, 3.0, key="c2") / 100
            else:
                commercial_rate = st.number_input("商贷年利率（%）", min_value=0.0, max_value=20.0, value=3.0, step=0.01, key="c3") / 100
            total_loan = fund_loan + commercial_loan

        term_years = st.slider("贷款期限（年）", 5, 30, 30)
        term_months = term_years * 12

        st.subheader("🔄 提前还款")
        initial_month = st.number_input("首次提前还款（第几个月）", 1, 120, 6)
        initial_prepay = st.number_input("首次金额（万元）", min_value=0.0, value=18.0, step=0.1) * 10000
        
        # 新增：提前还款分配方式选择
        if loan_type == "公积金+商贷":
            prepay_allocation = st.selectbox(
                "提前还款分配方式",
                ["优先还商贷", "优先还公积金", "按比例分配", "仅还商贷", "仅还公积金"]
            )
            
            # 当选择按比例分配时，显示比例设置
            if prepay_allocation == "按比例分配" and commercial_loan > 0 and fund_loan > 0:
                total_ratio = commercial_loan + fund_loan
                default_com_ratio = (commercial_loan / total_ratio) * 100
                
                st.subheader("📊 分配比例设置")
                user_commercial_ratio = st.slider("商贷比例 (%)", 0.0, 100.0, default_com_ratio, 0.1, key="commercial_ratio")
                user_fund_ratio = st.slider("公积金比例 (%)", 0.0, 100.0, 100-default_com_ratio, 0.1, key="fund_ratio")
                
                # 确保比例之和为100%
                if abs(user_commercial_ratio + user_fund_ratio - 100) > 0.1:
                    st.warning("⚠️ 比例之和应为100%，已自动调整")
                    user_fund_ratio = 100 - user_commercial_ratio
                
                st.info(f"商贷: {user_commercial_ratio:.1f}% | 公积金: {user_fund_ratio:.1f}%")
        else:
            prepay_allocation = "优先还商贷"
            
        freq = st.radio("后续频率", ["每年", "每月", "仅一次"])
        amount = st.number_input("每次金额（万元）", min_value=0.0, value=10.0, step=0.1) * 10000
        method = st.radio("提前还款后", ["缩短年限", "减少月供"])
        reduction = "shorten_term" if method == "缩短年限" else "reduce_payment"

        st.subheader("📈 投资对比")
        invest_ret = st.slider("年投资收益率（%）", 0.0, 15.0, 4.0) / 100

    if st.button("开始模拟"):
        with st.spinner("正在计算..."):
            histories = {}
            results = {}

            # 根据分配方式计算每个贷款的提前还款金额
            if loan_type == "公积金+商贷" and commercial_loan > 0 and fund_loan > 0:
                if prepay_allocation == "优先还商贷":
                    # 先还商贷，剩余还公积金
                    commercial_prepay = min(initial_prepay, commercial_loan)
                    fund_prepay = max(0, initial_prepay - commercial_prepay)
                    commercial_amount = min(amount, commercial_loan - commercial_prepay) if commercial_loan > 0 else 0
                    fund_amount = max(0, amount - commercial_amount)
                elif prepay_allocation == "优先还公积金":
                    # 先还公积金，剩余还商贷
                    fund_prepay = min(initial_prepay, fund_loan)
                    commercial_prepay = max(0, initial_prepay - fund_prepay)
                    fund_amount = min(amount, fund_loan - fund_prepay) if fund_loan > 0 else 0
                    commercial_amount = max(0, amount - fund_amount)
                elif prepay_allocation == "按比例分配":
                    # 使用用户设置的比例
                    commercial_ratio = user_commercial_ratio / 100  # 转换为小数
                    fund_ratio = user_fund_ratio / 100
                    commercial_prepay = initial_prepay * commercial_ratio
                    fund_prepay = initial_prepay * fund_ratio
                    commercial_amount = amount * commercial_ratio
                    fund_amount = amount * fund_ratio
                elif prepay_allocation == "仅还商贷":
                    commercial_prepay = initial_prepay
                    fund_prepay = 0
                    commercial_amount = amount
                    fund_amount = 0
                elif prepay_allocation == "仅还公积金":
                    commercial_prepay = 0
                    fund_prepay = initial_prepay
                    commercial_amount = 0
                    fund_amount = amount
            else:
                # 纯商贷情况
                commercial_prepay = initial_prepay
                fund_prepay = 0
                commercial_amount = amount
                fund_amount = 0

            # 分别模拟每个贷款的提前还款
            loan_configs = [
                ("商贷", commercial_loan, commercial_rate, commercial_prepay, commercial_amount),
                ("公积金", fund_loan, fund_rate, fund_prepay, fund_amount)
            ]

            for name, P, r, prepay_init, prepay_amt in loan_configs:
                if P <= 0: 
                    continue
                
                # 确定提前还款频率
                if freq == "每年":
                    frequency = "yearly"
                elif freq == "每月":
                    frequency = "monthly"
                elif freq == "仅一次":
                    frequency = "仅一次"
                else:
                    frequency = "yearly"
                
                # 对于"仅一次"，后续金额为0
                actual_prepay_amt = 0 if freq == "仅一次" else prepay_amt
                
                hist, months, interest, final_pmt = simulate_prepayment(
                    P, r, term_months, initial_month, prepay_init, actual_prepay_amt,
                    frequency, reduction
                )
                histories[name] = hist
                results[name] = {"months": months, "interest": interest, "final_pmt": final_pmt}

            # 根据分配方式动态计算提前还款
            if loan_type == "公积金+商贷":
                # 创建动态优先还款策略
                commercial_balance = commercial_loan
                fund_balance = fund_loan
                
                # 初始化数据存储
                months_data = []
                month = 0
                
                # 计算每月基本月供
                commercial_payment = calculate_monthly_payment(commercial_loan, commercial_rate, term_months) if commercial_loan > 0 else 0
                fund_payment = calculate_monthly_payment(fund_loan, fund_rate, term_months) if fund_loan > 0 else 0
                
                # 确定提前还款频率和金额
                if freq == "每年":
                    prepay_frequency = 12
                elif freq == "每月":
                    prepay_frequency = 1
                elif freq == "仅一次":
                    prepay_frequency = 999999  # 很大的数字，确保只在第一次触发
                else:
                    prepay_frequency = 12
                
                # 跟踪是否还有商贷和公积金
                has_commercial = commercial_loan > 0
                has_fund = fund_loan > 0
                
                # 模拟每个月
                while month <= term_months and (commercial_balance > 1 or fund_balance > 1):
                    # 计算当月利息
                    commercial_interest = commercial_balance * commercial_rate / 12 if has_commercial else 0
                    fund_interest = fund_balance * fund_rate / 12 if has_fund else 0
                    
                    # 计算当月本金
                    commercial_principal = commercial_payment - commercial_interest if has_commercial else 0
                    fund_principal = fund_payment - fund_interest if has_fund else 0
                    
                    # 处理提前还款 - 修复首次还款时机
                    prepay_amount = 0
                    if month + 1 == initial_month:  # 第initial_month个月才进行首次提前还款
                        prepay_amount = initial_prepay
                    elif month + 1 > initial_month and freq != "仅一次":
                        if freq == "每年":
                            if (month + 1 - initial_month) % 12 == 0:
                                prepay_amount = amount
                        elif freq == "每月":
                            prepay_amount = amount
                    
                    # 根据分配策略分配提前还款金额
                    commercial_prepay = 0
                    fund_prepay = 0
                    
                    if prepay_amount > 0:
                        if prepay_allocation == "优先还商贷":
                            # 优先还商贷，商贷还完后还公积金
                            if commercial_balance > 1:
                                commercial_prepay = min(prepay_amount, commercial_balance - commercial_principal)
                                remaining_prepay = prepay_amount - commercial_prepay
                                if remaining_prepay > 0 and fund_balance > 1:
                                    fund_prepay = min(remaining_prepay, fund_balance - fund_principal)
                            else:
                                fund_prepay = min(prepay_amount, fund_balance - fund_principal)
                        
                        elif prepay_allocation == "优先还公积金":
                            # 优先还公积金，公积金还完后还商贷
                            if fund_balance > 1:
                                fund_prepay = min(prepay_amount, fund_balance - fund_principal)
                                remaining_prepay = prepay_amount - fund_prepay
                                if remaining_prepay > 0 and commercial_balance > 1:
                                    commercial_prepay = min(remaining_prepay, commercial_balance - commercial_principal)
                            else:
                                commercial_prepay = min(prepay_amount, commercial_balance - commercial_principal)
                        
                        elif prepay_allocation == "按贷款比例":
                            # 按贷款比例分配
                            total_loan_current = commercial_balance + fund_balance
                            if total_loan_current > 1:
                                commercial_ratio = commercial_balance / total_loan_current
                                fund_ratio = fund_balance / total_loan_current
                                commercial_prepay = prepay_amount * commercial_ratio
                                fund_prepay = prepay_amount * fund_ratio
                        
                        elif prepay_allocation == "平均分配":
                            # 平均分配
                            commercial_prepay = prepay_amount / 2
                            fund_prepay = prepay_amount / 2
                    
                    # 更新余额
                    new_commercial_balance = max(0, commercial_balance - commercial_principal - commercial_prepay)
                    new_fund_balance = max(0, fund_balance - fund_principal - fund_prepay)
                    
                    # 更新贷款状态
                    if new_commercial_balance <= 1:
                        has_commercial = False
                    if new_fund_balance <= 1:
                        has_fund = False
                    
                    # 记录数据
                    months_data.append({
                        'month': month,
                        'total_balance': new_commercial_balance + new_fund_balance,
                        'commercial_balance': new_commercial_balance,
                        'fund_balance': new_fund_balance
                    })
                    
                    # 更新余额
                    commercial_balance = new_commercial_balance
                    fund_balance = new_fund_balance
                    month += 1
                
                # 创建详细的还款数据存储
                detailed_data = []
                commercial_balance = commercial_loan
                fund_balance = fund_loan
                total_interest_com = 0
                total_interest_fund = 0
                
                # 逐月计算详细还款数据
                month = 0
                while month <= term_months and (commercial_balance > 1 or fund_balance > 1):
                    # 计算当月利息
                    commercial_interest = commercial_balance * commercial_rate / 12 if commercial_balance > 1 else 0
                    fund_interest = fund_balance * fund_rate / 12 if fund_balance > 1 else 0
                    
                    total_interest_com += commercial_interest
                    total_interest_fund += fund_interest
                    
                    # 计算当月本金
                    commercial_principal = commercial_payment - commercial_interest if commercial_balance > 1 else 0
                    fund_principal = fund_payment - fund_interest if fund_balance > 1 else 0
                    
                    # 处理提前还款
                    prepay_amount = 0
                    if month == 0:
                        prepay_amount = initial_prepay
                    elif month % prepay_frequency == 0 and freq != "仅一次":
                        prepay_amount = amount
                    
                    # 根据分配策略分配提前还款金额
                    commercial_prepay = 0
                    fund_prepay = 0
                    
                    if prepay_amount > 0:
                        if prepay_allocation == "优先还商贷":
                            if commercial_balance > 1:
                                commercial_prepay = min(prepay_amount, commercial_balance - commercial_principal)
                                remaining_prepay = prepay_amount - commercial_prepay
                                if remaining_prepay > 0 and fund_balance > 1:
                                    fund_prepay = min(remaining_prepay, fund_balance - fund_principal)
                            else:
                                fund_prepay = min(prepay_amount, fund_balance - fund_principal)
                        
                        elif prepay_allocation == "优先还公积金":
                            if fund_balance > 1:
                                fund_prepay = min(prepay_amount, fund_balance - fund_principal)
                                remaining_prepay = prepay_amount - fund_prepay
                                if remaining_prepay > 0 and commercial_balance > 1:
                                    commercial_prepay = min(remaining_prepay, commercial_balance - commercial_principal)
                            else:
                                commercial_prepay = min(prepay_amount, commercial_balance - commercial_principal)
                        
                        elif prepay_allocation == "按贷款比例":
                            total_loan_current = commercial_balance + fund_balance
                            if total_loan_current > 1:
                                commercial_ratio = commercial_balance / total_loan_current
                                fund_ratio = fund_balance / total_loan_current
                                commercial_prepay = prepay_amount * commercial_ratio
                                fund_prepay = prepay_amount * fund_ratio
                        
                        elif prepay_allocation == "平均分配":
                            commercial_prepay = prepay_amount / 2
                            fund_prepay = prepay_amount / 2
                    
                    # 更新余额
                    new_commercial_balance = max(0, commercial_balance - commercial_principal - commercial_prepay)
                    new_fund_balance = max(0, fund_balance - fund_principal - fund_prepay)
                    
                    # 存储详细数据
                    row_data = {
                        'month': month + 1,
                        'total_balance': new_commercial_balance + new_fund_balance,
                        'commercial_balance': new_commercial_balance,
                        'fund_balance': new_fund_balance,
                        'commercial_principal': commercial_principal,
                        'commercial_interest': commercial_interest,
                        'commercial_prepay': commercial_prepay,
                        'fund_principal': fund_principal,
                        'fund_interest': fund_interest,
                        'fund_prepay': fund_prepay,
                        'total_payment': commercial_payment + fund_payment + prepay_amount,
                        'commercial_payment': commercial_payment,
                        'fund_payment': fund_payment
                    }
                    detailed_data.append(row_data)
                    
                    # 更新余额
                    commercial_balance = new_commercial_balance
                    fund_balance = new_fund_balance
                    month += 1
                
                # 创建合并的数据框
                df_merged = pd.DataFrame(detailed_data)
                total_interest = total_interest_com + total_interest_fund
                
            else:
                # 只有商贷的情况 - 使用原有的模拟方式
                commercial_payment = calculate_monthly_payment(commercial_loan, commercial_rate, term_months)
                frequency = "yearly" if freq == "每年" else ("monthly" if freq == "每月" else "仅一次")
                actual_prepay_amt = 0 if freq == "仅一次" else amount
                
                hist, months, interest, final_pmt = simulate_prepayment(
                    commercial_loan, commercial_rate, term_months, 0, initial_prepay, actual_prepay_amt,
                    frequency, reduction
                )
                
                # 转换为详细数据格式
                detailed_data = []
                for i, (month, balance) in enumerate(hist):
                    # 计算每月详细数据
                    interest_payment = max(0, balance * commercial_rate / 12)
                    principal_payment = commercial_payment - interest_payment
                    prepay_amount = 0
                    
                    # 确定是否提前还款 - 修复首次还款时机
                    prepay_amount = 0
                    if month + 1 == initial_month:  # 第initial_month个月才进行首次提前还款
                        prepay_amount = initial_prepay
                    elif month + 1 > initial_month and freq != "仅一次":
                        if freq == "每年":
                            if (month + 1 - initial_month) % 12 == 0:
                                prepay_amount = amount
                        elif freq == "每月":
                            prepay_amount = amount
                    
                    row_data = {
                        'month': month + 1,
                        'total_balance': balance,
                        'commercial_balance': balance,
                        'fund_balance': 0,
                        'commercial_principal': principal_payment,
                        'commercial_interest': interest_payment,
                        'commercial_prepay': prepay_amount,
                        'fund_principal': 0,
                        'fund_interest': 0,
                        'fund_prepay': 0,
                        'total_payment': commercial_payment + prepay_amount,
                        'commercial_payment': commercial_payment,
                        'fund_payment': 0
                    }
                    detailed_data.append(row_data)
                
                df_merged = pd.DataFrame(detailed_data)
                total_interest = interest
            
            df_merged = df_merged.sort_values('month')

            # ✅ 关键修复：强制转换为数值类型并清理
            df_merged['total_balance'] = pd.to_numeric(df_merged['total_balance'], errors='coerce')
            df_merged = df_merged.dropna(subset=['total_balance'])
            df_merged = df_merged[df_merged['total_balance'] >= 0]
            df_merged = df_merged[np.isfinite(df_merged['total_balance'])]

            # ✅ 修复组合贷款的还清时间计算
            # 使用数据中的实际最大月份数
            total_months = df_merged[df_merged['total_balance'] > 1e-3]['month'].max() if len(df_merged[df_merged['total_balance'] > 1e-3]) > 0 else 0
            total_interest = sum(r["interest"] for r in results.values())  # 单位：元
            
            # 计算分贷款月供
            commercial_payment = 0
            fund_payment = 0
            
            if commercial_loan > 0:
                commercial_payment = calculate_monthly_payment(commercial_loan, commercial_rate, term_months)
            if fund_loan > 0:
                fund_payment = calculate_monthly_payment(fund_loan, fund_rate, term_months)
            
            initial_payment = commercial_payment + fund_payment

            # 分贷款利息已经在前面计算好了
            if loan_type != "公积金+商贷":
                # 只有商贷的情况
                total_interest_com = total_interest / 10000  # 转换为万元
                total_interest_fund = 0
            else:
                # 组合贷款的情况
                total_interest_com = total_interest_com / 10000  # 转换为万元
                total_interest_fund = total_interest_fund / 10000  # 转换为万元
            
            # 保存数据（单位转换为万）
            loan_data = {
                'total_loan': total_loan / 10000,
                'term_years': term_years,
                'rate': 0,  # 不再使用加权利率
                'commercial_rate': commercial_rate,
                'fund_rate': fund_rate,
                'commercial_loan': commercial_loan / 10000,
                'fund_loan': fund_loan / 10000,
                'initial_payment': initial_payment / 10000,
                'prepayment_strategy': f"首次{initial_prepay/10000:.1f}万" + ("" if freq == "仅一次" else f"，后续{freq}{amount/10000:.1f}万"),
                'prepayment_allocation': prepay_allocation if loan_type == "公积金+商贷" else "纯商贷",
                'final_month': total_months,
                'total_interest': total_interest / 10000,  # 确保单位是万元
                'total_interest_com': total_interest_com,  # 商贷利息（万元）
                'total_interest_fund': total_interest_fund  # 公积金利息（万元）
            }
            st.session_state['loan_data'] = loan_data

            # 显示详细的分贷款明细
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("总贷款", f"{total_loan/10000:.1f}万", delta=None)
                st.metric("月供", f"{initial_payment/10000:.2f}万", delta=None)
            with col2:
                if commercial_loan > 0:
                    st.metric("商贷", f"{commercial_loan/10000:.1f}万", delta=None)
                    st.metric("商贷利率", f"{commercial_rate*100:.2f}%", delta=None)
            with col3:
                if fund_loan > 0:
                    st.metric("公积金", f"{fund_loan/10000:.1f}万", delta=None)
                    st.metric("公积金利率", f"{fund_rate*100:.2f}%", delta=None)

            # 分贷款利息已在上面的loan_data中计算

            # 显示利息明细
            st.subheader("💰 利息支出明细")
            

            
            col_int1, col_int2, col_int3 = st.columns(3)
            with col_int1:
                st.metric("总利息", f"{total_interest/10000:.1f}万", delta=None)
            with col_int2:
                if commercial_loan > 0:
                    st.metric("商贷利息", f"{loan_data['total_interest_com']:.1f}万", delta=None)
            with col_int3:
                if fund_loan > 0:
                    st.metric("公积金利息", f"{loan_data['total_interest_fund']:.1f}万", delta=None)

            # 绘图 - 优化图表显示，添加分贷款曲线
            fig1, ax1 = plt.subplots(figsize=(14, 8))
            try:
                # 确保数据类型正确
                months = np.array(df_merged['month'].tolist(), dtype=np.float64)
                balances = np.array(df_merged['total_balance'].tolist(), dtype=np.float64) / 10000.0
                commercial_balances = np.array(df_merged['commercial_balance'].tolist(), dtype=np.float64) / 10000.0
                fund_balances = np.array(df_merged['fund_balance'].tolist(), dtype=np.float64) / 10000.0
                
                # 清理无效数据
                valid_mask = np.isfinite(months) & np.isfinite(balances)
                months_valid = months[valid_mask]
                balances_valid = balances[valid_mask]
                commercial_balances_valid = commercial_balances[valid_mask]
                fund_balances_valid = fund_balances[valid_mask]
                
                if len(months_valid) > 0:
                    # 总余额曲线
                    ax1.plot(months_valid, balances_valid, 'b-', linewidth=4, label="总剩余本金")
                    ax1.fill_between(months_valid, 0, balances_valid, alpha=0.3, color='lightblue')
                    
                    # 分贷款曲线
                    if commercial_loan > 0:
                        ax1.plot(months_valid, commercial_balances_valid, 'r--', linewidth=2, label="商贷剩余本金")
                    if fund_loan > 0:
                        ax1.plot(months_valid, fund_balances_valid, 'g--', linewidth=2, label="公积金剩余本金")
                    
                    # 添加起始点和终点标记
                    ax1.scatter([0], [total_loan/10000], color='green', s=100, zorder=5, label='起始')
                    ax1.scatter([total_months], [0], color='red', s=100, zorder=5, label='还清')
                    
                    # 优化网格和刻度
                    max_balance = max(balances_valid) if len(balances_valid) > 0 else total_loan/10000
                    y_step = max(1, int(max_balance / 8))  # 根据最大值调整步长，确保有足够的刻度
                    y_ticks = np.arange(0, max_balance + y_step, y_step)
                    ax1.set_yticks(y_ticks)
                    ax1.set_yticklabels([f'{y:.0f}万' for y in y_ticks], fontsize=12)
                    
                    # 设置x轴为年份单位，更直观
                    max_month = max(months_valid) if len(months_valid) > 0 else term_months
                    x_step = max(6, int(max_month / 8))  # 更密集的刻度
                    x_ticks = np.arange(0, max_month + x_step, x_step)
                    ax1.set_xticks(x_ticks)
                    ax1.set_xticklabels([f'{x//12}年' if x >= 12 else f'{x}月' for x in x_ticks], fontsize=12)
                    
                    # 确保x轴范围覆盖整个贷款期限
                    ax1.set_xlim(0, max_month)
                    
                    # 优化标题和标签
                    ax1.set_title("贷款剩余本金变化曲线", fontsize=18, fontweight='bold', pad=20)
                    ax1.set_xlabel("时间", fontsize=14, labelpad=10)
                    ax1.set_ylabel("剩余本金（万元）", fontsize=14, labelpad=10)
                    
                    # 优化网格
                    ax1.grid(True, alpha=0.4, linestyle='-', linewidth=0.8)
                    ax1.set_facecolor('#f8f9fa')
                    
                    # 优化图例
                    ax1.legend(fontsize=12, loc='upper right')
                    
                    # 添加关键节点标注
                    for year in [1, 3, 5, 10]:
                        month = year * 12
                        if month <= total_months:
                            balance_at_year = df_merged[df_merged['month'] <= month]['total_balance'].iloc[-1] / 10000
                            ax1.annotate(f'{year}年\n{balance_at_year:.0f}万', 
                                       xy=(month, balance_at_year), 
                                       xytext=(10, 10), textcoords='offset points',
                                       bbox=dict(boxstyle='round,pad=0.3', facecolor='yellow', alpha=0.7),
                                       arrowprops=dict(arrowstyle='->', connectionstyle='arc3,rad=0'))
                    
                    st.pyplot(fig1)
                    plt.close(fig1)
                else:
                    st.error("数据错误：无法生成贷款剩余本金图表")
            except Exception as e:
                st.error(f"绘图错误：{str(e)}")
                st.write("数据示例：")
                st.write(df_merged[['month', 'total_balance']].head())

            # 使用动画效果显示结果
            with st.spinner("正在生成详细分析..."):
                st.success(f"✅ 预计第 **{total_months}** 个月还清（约 **{total_months//12}年{total_months%12}个月**）")
                
                # 创建进度条动画
                progress_bar = st.progress(0)
                for i in range(100):
                    time.sleep(0.01)
                    progress_bar.progress(i + 1)
                progress_bar.empty()
                
                # 📊 关键节点分析 - 简洁表格显示
            milestone_months = [12, 36, 60, 120, total_months]
            st.write("**关键节点分析：**")
            
            analysis_data = []
            for month in milestone_months:
                if month <= total_months:
                    actual_months = df_merged['month'].values
                    if month in actual_months:
                        idx = df_merged[df_merged['month'] == month].index[0]
                    else:
                        idx = np.argmin(np.abs(actual_months - month))
                    
                    total_balance = df_merged.iloc[idx]['total_balance'] / 10000
                    commercial_balance = df_merged.iloc[idx]['commercial_balance'] / 10000
                    fund_balance = df_merged.iloc[idx]['fund_balance'] / 10000
                    
                    years = month // 12
                    
                    row = {'时间': f"{years}年"}
                    if commercial_loan > 0:
                        row['商贷'] = f"{commercial_balance:.1f}万"
                    if fund_loan > 0:
                        row['公积金'] = f"{fund_balance:.1f}万"
                    row['总计'] = f"{total_balance:.1f}万"
                    
                    analysis_data.append(row)
            
            if analysis_data:
                st.dataframe(pd.DataFrame(analysis_data), use_container_width=True)

            # 📊 详细还款明细 - 可展开收起，支持分页
            st.subheader("📋 详细还款明细")
            
            # 创建详细数据表格
            detail_df = df_merged.copy()
            
            # 添加更多计算字段
            detail_df['commercial_total_principal'] = detail_df['commercial_principal'] + detail_df['commercial_prepay']
            detail_df['fund_total_principal'] = detail_df['fund_principal'] + detail_df['fund_prepay']
            detail_df['year_month'] = detail_df['month'].apply(lambda x: f"第{x//12+1}年{x%12+1}月")
            
            # 格式化数据用于显示
            display_columns = []
            
            # 基本列
            display_df = pd.DataFrame()
            display_df['期数'] = detail_df['month']
            display_df['时间'] = detail_df['year_month']
            display_df['总还款'] = (detail_df['total_payment'] / 10000).round(2)
            
            if commercial_loan > 0:
                display_df['商贷月供'] = (detail_df['commercial_payment'] / 10000).round(2)
                display_df['商贷本金'] = (detail_df['commercial_total_principal'] / 10000).round(2)
                display_df['商贷利息'] = (detail_df['commercial_interest'] / 10000).round(2)
                display_df['商贷余额'] = (detail_df['commercial_balance'] / 10000).round(2)
            
            if fund_loan > 0:
                display_df['公积金月供'] = (detail_df['fund_payment'] / 10000).round(2)
                display_df['公积金本金'] = (detail_df['fund_total_principal'] / 10000).round(2)
                display_df['公积金利息'] = (detail_df['fund_interest'] / 10000).round(2)
                display_df['公积金余额'] = (detail_df['fund_balance'] / 10000).round(2)
            
            # 创建可展开的明细区域
            with st.expander("📊 点击查看详细还款明细", expanded=False):
                
                # 分页控制
                total_rows = len(display_df)
                items_per_page = 100
                total_pages = (total_rows + items_per_page - 1) // items_per_page
                
                if total_pages > 1:
                    col_page1, col_page2, col_page3 = st.columns([1, 2, 1])
                    with col_page2:
                        current_page = st.select_slider(
                            "选择页码",
                            options=range(1, total_pages + 1),
                            value=1,
                            key="page_selector"
                        )
                    
                    start_idx = (current_page - 1) * items_per_page
                    end_idx = min(start_idx + items_per_page, total_rows)
                    display_page = display_df.iloc[start_idx:end_idx]
                    
                    st.info(f"显示第 {start_idx + 1} - {end_idx} 条记录，共 {total_rows} 条")
                else:
                    display_page = display_df
                    current_page = 1
                
                # 显示表格
                st.dataframe(
                    display_page,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "期数": st.column_config.NumberColumn("期数", format="%d"),
                        "时间": st.column_config.TextColumn("时间"),
                        "总还款": st.column_config.NumberColumn("总还款(万元)", format="%.2f"),
                        "商贷月供": st.column_config.NumberColumn("商贷月供(万元)", format="%.2f"),
                        "商贷本金": st.column_config.NumberColumn("商贷本金(万元)", format="%.2f"),
                        "商贷利息": st.column_config.NumberColumn("商贷利息(万元)", format="%.2f"),
                        "商贷余额": st.column_config.NumberColumn("商贷余额(万元)", format="%.2f"),
                        "公积金月供": st.column_config.NumberColumn("公积金月供(万元)", format="%.2f"),
                        "公积金本金": st.column_config.NumberColumn("公积金本金(万元)", format="%.2f"),
                        "公积金利息": st.column_config.NumberColumn("公积金利息(万元)", format="%.2f"),
                        "公积金余额": st.column_config.NumberColumn("公积金余额(万元)", format="%.2f"),
                    }
                )
                
                # 下载详细数据
                csv = display_df.to_csv(index=False)
                st.download_button(
                    label="📥 下载详细还款计划表",
                    data=csv,
                    file_name=f"还款明细表_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv",
                )

            # ✅ 修复投资对比计算 - 分别计算商贷和公积金的原始利息
            original_commercial_interest = 0
            original_fund_interest = 0
            
            if commercial_loan > 0:
                original_commercial_interest = calculate_total_interest(commercial_loan, commercial_rate, term_months)
            if fund_loan > 0:
                original_fund_interest = calculate_total_interest(fund_loan, fund_rate, term_months)
            
            original_total_interest = original_commercial_interest + original_fund_interest
            saved_interest = (original_total_interest - total_interest) / 10000  # 转换为万元并确保为正
            saved_interest = max(saved_interest, 0)  # 确保不为负数
            future_value = initial_prepay * (1 + invest_ret/12)**total_months / 10000
            
            st.subheader("📈 投资 vs 提前还款对比")
            col_inv1, col_inv2, col_inv3 = st.columns(3)
            with col_inv1:
                st.metric("投资终值", f"{future_value:.1f}万", delta=None)
            with col_inv2:
                st.metric("节省利息", f"{saved_interest:.1f}万", delta=None)
            with col_inv3:
                if future_value > saved_interest:
                    st.metric("推荐", "投资", delta=None)
                    st.warning("⚠️ 在当前收益下，投资可能更划算")
                else:
                    st.metric("推荐", "提前还款", delta=None)
                    st.success("✅ 提前还款更优")

            # 生成 PDF - 添加动画效果
            with st.spinner("正在生成PDF报告..."):
                pdf_buffer = generate_pdf_report(loan_data, {"Loan Balance Curve": fig1})
                st.download_button("📄 下载PDF报告", pdf_buffer, "financial_report.pdf")

        # AI 建议区域 - 使用expander避免页面刷新
        st.markdown("---")
        
        # 使用expander来动态加载内容
        ai_expander = st.expander("🧠 点击查看AI财务优化建议", expanded=False)
        
        with ai_expander:
            if 'loan_data' not in st.session_state:
                st.warning("⚠️ 请先运行贷款模拟后再获取建议！")
            else:
                try:
                    # 准备用户数据
                    user_data = st.session_state['loan_data'].copy()
                    user_data.update({
                        'monthly_income': st.session_state.get('monthly_income', 0),
                        'monthly_expense': st.session_state.get('monthly_expense', 0),
                        'monthly_savings': st.session_state.get('monthly_savings', 0),
                        'emergency_fund': st.session_state.get('emergency_fund', 0),
                        'net_worth': st.session_state.get('net_worth', 0),
                        'invest_return': invest_ret
                    })
                    
                    # 确保必要的键存在
                    user_data.setdefault('total_loan', 0)
                    user_data.setdefault('term_years', 0)
                    user_data.setdefault('prepayment_strategy', '标准还款')
                    user_data.setdefault('final_month', 0)
                    user_data.setdefault('total_interest', 0)
                    
                    # 获取AI建议
                    with st.spinner("🤖 AI正在分析您的财务情况..."):
                        ai_advice = get_ai_financial_advice(user_data)
                        
                    # 保存建议到session state
                    st.session_state['ai_advice'] = ai_advice
                    st.session_state['loan_data']['ai_advice'] = ai_advice
                    
                    # 使用expander显示建议，避免页面杂乱
                    advice_expander = st.expander("📊 查看AI财务优化建议", expanded=True)
                    with advice_expander:
                        # 将建议按段落分割并格式化显示
                        paragraphs = ai_advice.split('\n')
                        for para in paragraphs:
                            if para.strip():
                                if para.startswith('**') and para.endswith('**'):
                                    st.subheader(para.replace('**', ''))
                                elif para.startswith('1.') or para.startswith('2.') or para.startswith('3.'):
                                    st.markdown(para)
                                else:
                                    st.info(para)
                        
                        # 添加复制功能
                        st.code(ai_advice, language="text")
                        
                except Exception as e:
                    st.error(f"获取AI建议时出错：{str(e)}")
                    st.info("💡 请检查网络连接或稍后重试")
        
        # 显示已保存的建议（如果有）
        elif 'ai_advice' in st.session_state and 'loan_data' in st.session_state:
            with st.expander("📊 查看已保存的AI建议", expanded=False):
                paragraphs = st.session_state['ai_advice'].split('\n')
                for para in paragraphs:
                    if para.strip():
                        if para.startswith('**') and para.endswith('**'):
                            st.subheader(para.replace('**', ''))
                        elif para.startswith('1.') or para.startswith('2.') or para.startswith('3.'):
                            st.markdown(para)
                        else:
                            st.info(para)
                st.code(st.session_state['ai_advice'], language="text")

# ============ TAB 2: 家庭财务 ============
with tab2:
    st.header("📊 家庭财务仪表盘")

    col1, col2, col3 = st.columns(3)
    with col1:
        monthly_income = st.number_input("月收入（元）", 5000, 500000, 30000, key="inc")
    with col2:
        monthly_expense = st.number_input("月支出（元）", 2000, 400000, 20000, key="exp")
    with col3:
        emergency_fund = st.number_input("应急基金（元）", 10000, 1000000, 100000, key="emg")

    col4, col5 = st.columns(2)
    with col4:
        net_worth = st.number_input("净资产（元）", 0, 10000000, 500000, key="net")
    with col5:
        st.write("### 财务健康指标")
        
    # 计算财务指标
    monthly_savings = monthly_income - monthly_expense
    savings_rate = monthly_savings / monthly_income if monthly_income > 0 else 0
    emergency_months = emergency_fund / monthly_expense if monthly_expense > 0 else 0
    
    # 显示指标
    st.metric("月结余", f"{monthly_savings:,} 元", 
              delta=f"{monthly_savings/monthly_income*100:.1f}%" if monthly_income > 0 else "0%")
    st.metric("储蓄率", f"{savings_rate*100:.1f}%")
    st.metric("应急基金覆盖月数", f"{emergency_months:.1f} 个月")
    
    # 保存到session state
    st.session_state['monthly_income'] = monthly_income
    st.session_state['monthly_expense'] = monthly_expense
    st.session_state['monthly_savings'] = monthly_savings
    st.session_state['emergency_fund'] = emergency_fund
    st.session_state['net_worth'] = net_worth
    
    # 家庭理财标签页中的AI建议
    st.subheader("🧠 AI财务建议")
    
    if st.button("获取个性化AI建议", key="family_ai_btn"):
        try:
            # 准备家庭财务数据
            family_data = {
                'monthly_income': monthly_income,
                'monthly_expense': monthly_expense,
                'monthly_savings': monthly_savings,
                'emergency_fund': emergency_fund,
                'net_worth': net_worth,
                'savings_rate': savings_rate,
                'emergency_months': emergency_months
            }
            
            # 如果有贷款数据，合并进来
            if 'loan_data' in st.session_state:
                family_data.update(st.session_state['loan_data'])
            
            # 获取AI建议
            with st.spinner("🤖 AI正在分析您的家庭财务..."):
                family_ai_advice = get_ai_financial_advice(family_data)
                st.session_state['family_ai_advice'] = family_ai_advice
                
        except Exception as e:
            st.error(f"获取AI建议时出错：{str(e)}")
    
    # 显示AI建议
    if 'family_ai_advice' in st.session_state:
        st.info(st.session_state['family_ai_advice'])
    elif 'ai_advice' in st.session_state:
        st.info(st.session_state['ai_advice'])
    else:
        st.info("📌 点击上方按钮获取基于您当前财务状况的个性化建议")
        
    # 饼图可视化
    if monthly_income > 0:
        fig, ax = plt.subplots(figsize=(6, 6))
        labels = ['月支出', '月结余']
        sizes = [monthly_expense, monthly_savings]
        colors = ['#ff9999', '#66b3ff']
        
        ax.pie(sizes, labels=labels, colors=colors, autopct='%1.1f%%', startangle=90)
        ax.axis('equal')
        st.pyplot(fig)
        emergency_fund = st.number_input("应急基金（元）", 0, 1000000, 100000, key="ef")

    monthly_savings = monthly_income - monthly_expense
    net_worth = st.number_input("净资产（元）", 0, 10000000, 500000, key="nw")

    st.session_state['monthly_income'] = monthly_income
    st.session_state['monthly_expense'] = monthly_expense
    st.session_state['monthly_savings'] = monthly_savings
    st.session_state['emergency_fund'] = emergency_fund
    st.session_state['net_worth'] = net_worth

    # 收支饼图
    try:
        fig2, ax2 = plt.subplots(figsize=(6, 4))
        labels = ['支出', '储蓄']
        sizes = [float(monthly_expense), float(max(monthly_savings, 0))]
        if sum(sizes) > 0:
            ax2.pie(sizes, labels=labels, autopct='%1.1f%%', colors=['#ff9999','#66b3ff'])
            ax2.set_title("月收支分布")
            st.pyplot(fig2)
        else:
            st.warning("请输入有效的收入和支出数据")
    except Exception as e:
        st.error(f"图表生成错误: {str(e)}")

    # 净资产预测
    try:
        months_ahead = 60
        proj = [float(net_worth + monthly_savings * m) for m in range(months_ahead)]
        
        fig3, ax3 = plt.subplots(figsize=(8, 4))
        months = np.array(range(months_ahead))
        values = np.array(proj) / 10000.0
        
        # 清理无效数据
        valid_mask = np.isfinite(values)
        if np.any(valid_mask):
            ax3.plot(months[valid_mask], values[valid_mask], 'g-', linewidth=2)
            ax3.set_title("净资产增长预测（5年）")
            ax3.set_xlabel("月份")
            ax3.set_ylabel("净资产（万元）")
            ax3.grid(True, alpha=0.3)
            st.pyplot(fig3)
        else:
            st.warning("请输入有效的净资产数据")
    except Exception as e:
        st.error(f"图表生成错误: {str(e)}")

    st.write(f"✅ 月结余：{monthly_savings:,.0f} 元")
    st.write(f"✅ 建议应急基金：{monthly_expense*3:,.0f} ~ {monthly_expense*6:,.0f} 元")
    if emergency_fund < monthly_expense * 3:
        st.warning("⚠️ 应急基金不足")


# ============ 页面底部 ============
st.markdown("---")
st.caption("💡 提示：本工具仅供参考，实际财务决策请结合个人情况。")