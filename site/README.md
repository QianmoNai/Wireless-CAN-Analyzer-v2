# 产品发布页 / Launch site

CAN Scope（Wireless CAN Analyzer v2）的官方发布页，中英双语单页，由 `.github/workflows/pages.yml` 部署到 GitHub Pages。

- `index.html`：页面本身，图片按 `img/<文件名>` 引用。
- `img/`：只放仓库里别处没有的图片（开发者模式模拟截图）。实机照片和界面截图在构建时从 `docs/assets/device`、`docs/assets/desktop`、`docs/assets/android` 复制进来，不重复提交。
- 规格表里「待补充」的三项（供电、尺寸重量、工作温度）有了实测数据后直接改 `index.html`。

本地预览：

```bash
rm -rf /tmp/can-scope-site && mkdir -p /tmp/can-scope-site/img
cp -r site/. /tmp/can-scope-site/
cp docs/assets/device/*.jpg docs/assets/desktop/*.png docs/assets/android/*.png /tmp/can-scope-site/img/
python3 -m http.server -d /tmp/can-scope-site 8000
```
