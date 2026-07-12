"""领域知识库 — 预置企业软件开发规范"""
import json
from pathlib import Path

# ISO/IEC/IEEE 29148:2018 核心要点
ISO_29148_KNOWLEDGE = """
## ISO/IEC/IEEE 29148:2018 系统和软件工程 — 需求工程

### 核心文档类型
1. 利益相关者需求规格说明 (StRS) — 定义利益相关者需求、目标和约束
2. 系统需求规格说明 (SyRS) — 详细功能需求和非功能需求
3. 软件需求规格说明 (SRS) — 软件层面的完整需求描述
4. 系统架构设计说明 (SADD) — 概要设计和详细设计
5. 软件测试文档 (STD) — 测试策略、用例、环境

### 关键要求
- 所有需求必须可追溯、可验证、可测试
- 需求应完整、一致、无歧义
- 接口定义必须明确，包含数据格式、协议和错误处理
- 变更管理：需求变更需走正式变更控制流程
- 配置管理：所有文档和代码纳入版本控制

### 质量属性
- 可靠性：MTBF ≥ 指标要求，故障恢复时间 ≤ SLA
- 安全性：通过安全审计与渗透测试
- 性能：响应时间 P95 ≤ 指标要求
- 可维护性：模块化设计，接口清晰，文档完整
- 可扩展性：支持水平扩展，核心模块热插拔
"""

# 企业软件安全编码规范
SECURITY_CODING_RULES = """
## 企业软件安全编码规范 (OWASP Top 10 + CWE Top 25)

### 注入防护
- SQL 注入防护：参数化查询 / ORM，禁止拼接 SQL
- 命令注入防护：禁止拼接系统命令，使用白名单参数
- LDAP/XML 注入：使用安全的 API 和编码库
- 所有外部输入必须验证（类型、长度、范围、格式、业务规则）

### 认证与授权
- 实施多因素认证（MFA）
- 密码存储使用 bcrypt/argon2 等强哈希算法
- 会话管理：使用安全的 HttpOnly/Secure Cookie
- 权限校验：最小权限原则，服务端强制鉴权
- JWT Token 有效期限制与刷新机制

### 敏感数据保护
- 传输加密：TLS 1.3，禁止明文传输
- 存储加密：AES-256-GCM 加密敏感字段
- 日志脱敏：禁止记录密码、Token、身份证号等
- 密钥管理：使用密钥管理服务（KMS），禁止硬编码

### 访问控制
- 服务端强制访问控制（前端校验仅为 UX）
- API 频率限制与防暴力破解
- CORS 白名单配置
- CSRF Token 防护

### 日志与监控
- 所有安全事件必须记录（登录/权限变更/敏感操作）
- 日志包含时间、用户、IP、操作、结果、审计 ID
- 日志完整性保护（防篡改、集中存储）
- 异常检测与实时告警

### 常见漏洞防范
- XSS：输出编码，CSP 头
- CSRF：SameSite Cookie + Token
- SSRF：URL 白名单，禁用内网地址
- 不安全的反序列化：白名单类，数字签名
- 依赖漏洞：定期依赖扫描与更新
"""

# 企业架构模式
ENTERPRISE_ARCHITECTURE_PATTERNS = """
## 企业软件常用架构模式

### 1. 分层架构 (Layered Architecture)
- 表现层 (Presentation) → 应用层 (Application) → 领域层 (Domain) → 基础设施层 (Infrastructure)
- 依赖方向：外层依赖内层，内层不感知外层
- 适用于：大多数企业应用、管理系统

### 2. 微服务架构 (Microservices)
- 按业务领域拆分为独立服务
- 每个服务独立部署、独立数据存储
- 服务间通信：同步 (REST/gRPC) + 异步 (消息队列)
- 适用于：大型复杂系统、多团队协作

### 3. 事件驱动架构 (Event-Driven)
- 服务通过事件总线解耦通信
- 模式：事件溯源 (Event Sourcing)、CQRS
- 适用于：高吞吐、松耦合的实时系统

### 4. 云原生模式 (Cloud-Native)
- 容器化部署 (Docker + Kubernetes)
- 声明式基础设施 (Infrastructure as Code)
- 可观测性：日志、指标、链路追踪三大支柱
- CI/CD Pipeline 自动化构建、测试、部署

### 5. 安全架构模式
- 零信任架构：默认不信任任何请求
- API Gateway 统一鉴权与限流
- 深度防御：网络/应用/数据多层防护
"""

def load_default_knowledge() -> dict:
    """加载预置领域知识"""
    return {
        "iso_29148": ISO_29148_KNOWLEDGE,
        "security_coding": SECURITY_CODING_RULES,
        "enterprise_architecture": ENTERPRISE_ARCHITECTURE_PATTERNS,
    }

def load_custom_knowledge(file_path: str) -> str:
    """从文件加载自定义知识"""
    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"知识文件不存在: {file_path}")
    return p.read_text(encoding="utf-8")
