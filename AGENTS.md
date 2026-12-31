# 项目协作约束

本仓库是运行中的 nginxWebUI（Python 后端 + Vue 前端）。为避免临时产物污染代码库，请遵守：

## 测试脚本与临时文件一律放 `.tmp/`

- 一次性验证脚本、探测脚本、测试脚本、截图、导出文件、临时数据目录、日志等，全部放在项目根目录的 `.tmp/` 下（已在 `.gitignore` 中忽略）。
  - 例：`.tmp/check-preview.py`、`.tmp/ui-test-home/`、`.tmp/shots/`
- **不要**把一次性脚本、调试文件、上传的 zip、测试数据或截图放到项目根目录、`app/`、`src/`、`tests/`、`docs/`。
- `.tmp/` 内的内容不会进入 git；用完请自行清理自己产生的文件。

## 运行测试

- pytest 统一带 `--basetemp`，避免在根目录生成 `pytest-of-*` 目录：
  ```powershell
  .venv\Scripts\python.exe -m pytest tests -p no:cacheprovider --basetemp=.tmp\pytest-run
  ```
  每次运行换一个不重复的目录名，例如 `.tmp\pytest-www`。
- 需要长期保留的正式测试才放进 `tests/` 并随代码提交；一次性的验证脚本不要放进 `tests/`。
- 前端校验：`npm run verify`（vue-tsc + vite build，产物写入 `app/static/ui/`，属于受跟踪的构建产物）。

## 不污染代码库

- 提交前看 `git status`；只提交有意义的源码、正式测试与构建产物。
- 根目录若出现 `nginxwebui-upload-*`、`pytest-of-*` 等临时目录，直接清理或移到 `.tmp/`。
- 运行时的上传临时目录放在服务数据目录 `data/temp/` 下（`settings.temp_dir`），不要再改回系统临时目录或进程当前目录。

## 前端改动：先展示效果，确认后再落地

用户要求：后续前端改动先把效果展示给用户确认，再正式实施，避免返工。

- 提案阶段不动正式构建产物（`app/static/ui/`）：在 `src/` 做临时修改，用 `npm run dev`
  （vite 开发服务，默认 5173，`/api`、`/adminPage` 代理到 `VITE_BACKEND`，默认 8080；
  可用 `--port <空闲端口> --strictPort` 换端口）起预览， headless 截图给用户确认。
- 需要演示数据时用隔离后端（8090 + `NGINXWEBUI_TEST_MODE=1` + 独立 `--project.home`），
  预览服务 `VITE_BACKEND` 指向它；不要往用户正式数据目录写演示数据。
- 用户确认后才保留修改并 `npm run verify` 更新正式产物；被否掉就 `git checkout -- src/...`
  还原临时修改。预览结束停掉 dev 服务、清理 `.tmp/` 临时脚本与数据。
- 纯文案/位置/配色类小改动也走同样流程：先给截图（可多方案对比），确认后再改。
