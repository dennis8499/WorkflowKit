# WorkflowKit

WorkflowKit 3.1.0 是 Codex 工作流程套件。它支援單一 Git Repository 和含直接子 Repo 的 Group，整合 Codebase Wiki 0.9.1、MergeReviewer 0.30.1、ReleaseReviewer 0.15.2、SecurityReviewer 0.1.0、Output Style 與 BMAD 7.2.1。

MergeReviewer v6 的首批 step 會以獨立 Codex CLI 查核可確認公開的相依版本，另計模型用量。發布摘要列出實際驗證的版本數，報告保留搜尋與開頁紀錄。使用 `--no-fetch` 時不會執行套件 Web Search。

隨附工具的上游提交與附件 SHA-256 記錄在 [來源快照](resources/offline-tools/source-snapshots.json)。歷史功能與驗證紀錄見 [發行說明](docs/releases)。

## 安裝

需要 Python 3.11+。解壓 `gitlab-workspace-kit-3.1.0.zip`，在 `workflow-kit/` 執行下列命令。

```powershell
python -X utf8 -B install.py --target C:\projects\MyProject
python -X utf8 -B install.py --target C:\projects\MyGroup --profile group
python -X utf8 -B install.py status C:\projects\MyProject --expected-version 3.1.0
python -X utf8 -B install.py rollback C:\projects\MyProject <交易路徑>
```

可用 `--profile repository` 明確指定單一 Repo。Group 使用共用 BMAD runtime，子 Repo 工作時傳入其明確路徑。已有外部 BMAD 時，安裝器保留原 runtime，並以 `status` 回報 `external`。隨附工具透過安裝根的 `.agents/gitlab-workspace-kit/run.py` 執行。BMAD 執行需要已安裝的 `uv`，隨附 Python 依賴由本機套件提供。Wiki 圖表發佈需要 Node.js 18+ 與本機瀏覽器。

## 選擇工作流程

| 要做的事 | 入口 |
|---|---|
| 選擇 BMAD 階段，或直接規劃、實作、驗證、查看進度 | `$wk-goal`、`$wk-plan`、`$wk-build`、`$wk-verify`、`$wk-project` |
| 問 Wiki、查原始碼、維護流程與需求或繪圖 | `$codebase-wiki` |
| 檢查分支差異中的缺陷或部署風險 | `$merge-reviewer`、`$release-reviewer` |
| 固定版本審查安全控制、複核既有告警與修補證據 | `$security-reviewer`，只給 Repo 審 HEAD，雙分支審差異，也可指定提交與路徑 |
| 調整本次回覆或產物的呈現方式 | `$output-style` |

工作台提供 **開始明確變更**、**繼續既有工作**、**查看進度與下一步**。BMAD 預設將工作項目與計畫保存在 `_bmad-output/`。使用 `$bmad` 選擇 initiative，或用 `$bmad-agent-po` 查看 ticket board。`built` 表示待審查，`done` 表示已驗收。Build Auto 需明確選用、同步子代理及本機提交探測通過。GitLab 綁定交付由工作台確認實際成果。Reviewer 在 `review-reports/` 留下原生報告，恢復時沿用原 request、固定 SHA 和已存草稿。

## 工作台進階功能

GitLab Workspace 0.63.0 搭配本機 2.1.0 套件，可在 Skills 表單選擇已發布的前次審查。上版檢查可設定關聯 Repo 的目前與預計版本、部署和回滾順序。進階請求使用 ReviewLaunchRequest/v2，基本審查維持 v1。詳見[審查啟動協定](resources/workflow-kit/common/references/review-launch.md)。

Wiki 環境診斷可透過工作台執行，或從安裝根目錄執行 `python -X utf8 -B .agents/skills/codebase-wiki/scripts/doctor.py --root . --format json`。檢查不會修復檔案。業務流程、規則及需求在 Ingest 中維護。

## 從舊版手動遷移

WorkflowKit 3.0.0 不支援從 1.x 或 2.x 直接升級。請在新的目錄安裝，再手動複製 Wiki、報告、BMAD 自訂設定及其他使用者資料。安裝器遇到舊版 WorkflowKit 管理標記時會停止，不會執行遷移。保留舊目錄直到確認新環境可用；不要複製安裝器管理的 Skills 或 manifest。

## 維護

```powershell
python -X utf8 -B scripts/workflow-kit-sources.py
python -X utf8 -B scripts/test.py
```

完整回歸以目前來源快照和新安裝流程為準，不需要舊版 Git 附件。編修套件指引後，先以 `--freeze-workspace` 更新快照，再以建置器的 `--sync-installer` 更新受追蹤的安裝器。

來源檢查預設只讀固定附件，`--archives-only` 可明確指定同一模式。比較本機來源時使用 `--source-repo TOOL=PATH`，可重複提供。凍結候選時同時指定 `--freeze --candidate-source TOOL=SHA --source-repo TOOL=PATH`。跨 Repo 測試以 `WORKFLOWKIT_WORKBENCH_ROOT` 指定已編譯的 GitlabWorkSpace checkout。

## 獨立發版

只發布本庫時，保留已核准的來源快照，核對 `VERSION`、README 和安裝器。上方完整驗證包含兩種安裝模式、升級、回滾及已安裝工具。確認 main 的 Python 3.11、3.14 驗證和產物後建立對應 `vX.Y.Z`，核對正式 ZIP、安裝器、`release.json` 及 `SHA256SUMS`。

[發版協調與驗測證據](docs/independent-releases.md)說明如何只選取要發版的 Repo、採用已發布的上游版本，或重用兩個 Reviewer 的特定案例。各庫可自行決定升版時機。
