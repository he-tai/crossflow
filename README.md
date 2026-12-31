# CrossFlow · 全赛道自媒体跨语种爆款工作台

100% Python 3 标准库（零 `pip` / `npm` 依赖），同时支持 **全无服务器 GitHub Actions + GitHub Pages 免费托管** 与 **自建服务器守护模式**。

### 核心能力速览
- **🎭 6 赛道人设一键切换**：内置 `AI视频与自媒体` / `商业搞钱与副业` / `职场打工人提效` / `设计美学与创意` / `跨境出海与独立站` + `自定义专属人设`，自动联动快捷抓源词、标签与 Gemini 改写口吻。
- **🖼 4 套高赞海报与自有截图嵌入**：支持 `浅色杂志` / **`备忘录爆款`（荧光笔+红角标贴纸）** / `暗黑极客` / `大字封面`，支持页面任意处直接 `⌘V` 粘贴或上传自有实测截图替换。
- **📱 手机端免解压一键存套卡**：支持移动端 `Web Share API` 直接呼出系统菜单批量存 `1080×1440` 高清套卡至手机相册或直发小红书，搭配手机底部 `选题库 / 改稿与存图` 双栏切换。
- **⭐ 跨日期囤稿箱 + 🎥 全屏口播提词器**：好选题一键囤入本地待发箱（严守日更 1 篇防刷屏限流），视频号/抖音口播稿一键开启全屏自动滚屏+镜像大字提词器。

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
