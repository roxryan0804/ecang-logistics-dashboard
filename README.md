# 备货计划看板 · 运去哪双仓

运去哪 API → PostgreSQL → 备货看板 + DeepSeek 日报 + AI 小助手。

## 数据来源（运去哪，无需易仓 Open API）

| 数据 | API |
|------|-----|
| 各仓 SKU 现有库存 | `POST /v1/inventory/batchList` |
| 全部订单（未发/已发/在途） | `POST /v1/saleOrder/findByPage` |
| 装柜计划 / 海运在途 | 入库计划接口 |
| **生产中** | ❌ API 无 → 看板「生产中（手工）」Tab 维护 |

## 每日自动流程（北京时间 · 24 小时一次）

| 时间 | 任务 |
|------|------|
| **00:00** | 全量同步运去哪（库存 + 订单 + 入库在途） |
| **08:00** | DeepSeek 生成备货预警日报 |
| 随时 | 网页 AI 小助手问答（基于已同步数据） |

## 预警规则

- 日均销量：近 **30** 天已发货订单
- 🔴 红线：可售天数 < **35** 天且无足够补货到仓
- 🟡 黄线：可售天数 < **45** 天
- 生产 **20** 天 + 海运 **15** 天（手工「生产中」按出厂日 +15 天计到仓）

## 配置（.env）

```env
YQN_API_KEY=你的x-api-key
YQN_WAREHOUSES=YUNQUNAWEST_BCF_CA_US,YQNEAST_TJ_CMP_GA_US
YQN_MOCK=false          # 生产环境关闭 Mock
DEEPSEEK_API_KEY=sk-... # 日报 + 小助手
```

## 本地启动

```bash
copy .env.example .env
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

看板：http://localhost:8000

## API

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/sync/run` | 手动同步 |
| GET | `/api/stock/plans` | 备货计划（SKU×仓） |
| GET/POST/DELETE | `/api/production/manual` | 手工「生产中」 |
| GET | `/api/ai/daily-report/latest` | 最新 DeepSeek 日报 |
| POST | `/api/ai/completions` | OpenAI 兼容 DeepSeek 转发（外部接入） |
| GET/PUT | `/api/settings/deepseek` | 网页/API 读取与保存 DeepSeek 配置 |
| POST | `/api/settings/deepseek/test` | 测试 DeepSeek 连接 |

## 部署

见 `deploy/docker-up.bat` 或 `deploy/install-systemd.sh`。
