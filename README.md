# 🏠 AI家庭财务仪表盘

一个基于Streamlit的智能贷款优化和家庭财务分析工具，集成通义千问AI提供个性化财务建议。

## ✨ 功能特色

- 📊 **智能贷款模拟**：支持商贷、公积金+商贷组合
- 💰 **提前还款优化**：多种策略对比分析
- 🤖 **AI财务建议**：基于通义千问的个性化建议
- 📈 **可视化分析**：图表展示贷款变化趋势
- 📄 **PDF报告**：生成专业财务分析报告
- 📱 **响应式设计**：支持桌面和移动端

## 🚀 快速部署

### 1. 一键部署到Streamlit Cloud

[![Deploy](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://share.streamlit.io/deploy)

**步骤**：
1. Fork本仓库到您的GitHub
2. 访问 [share.streamlit.io](https://share.streamlit.io)
3. 连接GitHub仓库
4. 配置API密钥（见下方）
5. 点击Deploy！

### 2. 本地运行

```bash
# 克隆项目
git clone https://github.com/your-username/ai-loan-dashboard.git
cd ai-loan-dashboard

# 安装依赖
pip install -r requirements.txt

# 运行应用
streamlit run app.py
```

## 🔐 API密钥配置

### Streamlit Cloud部署
1. 获取通义千问API密钥：[阿里云DashScope](https://dashscope.console.aliyun.com/)
2. 在Streamlit Cloud设置中添加Secrets：
   ```toml
   DASHSCOPE_API_KEY = "你的实际API密钥"
   ```

### 本地开发
```bash
# 设置环境变量
export DASHSCOPE_API_KEY="你的API密钥"
streamlit run app.py
```

## 📊 使用方法

1. **贷款设置**：输入贷款金额、利率、期限
2. **提前还款**：选择还款策略和金额
3. **运行模拟**：点击"开始模拟"查看结果
4. **AI建议**：展开"AI财务优化建议"获取个性化建议
5. **生成报告**：下载PDF格式的详细报告

## 🛠️ 技术栈

- **前端**：Streamlit
- **计算**：Pandas, NumPy
- **可视化**：Matplotlib
- **AI模型**：通义千问 (Qwen-Max)
- **报告**：FPDF2
- **部署**：Streamlit Cloud

## 📁 项目结构

```
ai-loan-dashboard/
├── app.py              # 主应用
├── requirements.txt    # 依赖列表
├── README.md          # 项目说明
├── DEPLOYMENT_GUIDE.md # 详细部署指南
└── .gitignore         # Git忽略规则
```

## 🤝 贡献

欢迎提交Issue和Pull Request！

## 📄 许可证

MIT License - 详见 [LICENSE](LICENSE) 文件

## 📞 联系

如有问题，请通过GitHub Issues联系我们。