# CrossFlow · 国内外双向信息差工作台（AI 视频与自媒体专版）

100% Python 3 标准库（零 `pip` / `npm` 依赖），同时支持 **全无服务器 GitHub Actions + GitHub Pages 免费托管** 与 **自建服务器守护模式**。

## 一、GitHub 全自动零成本托管（3 步开启）

1. **开启 GitHub Pages**：
   进入仓库 **Settings → Pages → Build and deployment → Source**，选择 **`GitHub Actions`**。
2. **（可选）配置云端每日自动 Gemini 精修**：
   进入 **Settings → Secrets and variables → Actions**：
   - 在 **Secrets** 新建 `GEMINI_API_KEY`（每天早 `08:00` 自动抓取时会提前用 Gemini 精读原文润色前 4 条重点选题；即使不配，也可在网页端填入只保存在你本机浏览器的 Key 随时直连润色）。
   - 在 **Variables** 可选新建 `AFFILIATE_RULES`、`GLOBAL_CTA`、`CN_CTA`。
3. **触发首次构建**：
   推送代码后会自动触发首次构建（也可进入 **Actions → CrossFlow Daily Build & GitHub Pages Deploy → Run workflow** 手动触发或输入特定垂直话题抓取），约 1 分钟后即可打开 `https://<你的用户名>.github.io/<仓库名>/` 使用。

> **隐私提示**：GitHub 免费版开启 GitHub Pages 需仓库为 `Public`（Secrets 里的 Key 绝对加密不外泄）。若希望仓库设为 `Private` 且网页加密访问，可将私有仓库免费关联至 **Cloudflare Pages**（Build command: `python3 hunt.py`，Build output directory: `output`）。

## 二、本地或服务器运行

```bash
# 自检
python3 -W error hunt.py --selftest

# 生成今日静态站点包（含本地同源固化配图 output/<date>/imgs/）
python3 hunt.py

# 启动带实时 API 的交互式后台服务
python3 hunt.py --serve --host 0.0.0.0 --port 8765
```
