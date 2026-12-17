# WorkflowKit

WorkflowKit 2.2.0 是 Codex 工作流程套件。它支援單一 Git Repository 和含直接子 Repo 的 Group，整合 Codebase Wiki 0.9.0、MergeReviewer 0.29.0、ReleaseReviewer 0.15.0、Output Style 與 BMAD 7.2.0。

隨附工具的上游提交與附件 SHA-256 記錄在 [來源快照](resources/offline-tools/source-snapshots.json)。歷史功能與驗證紀錄見 [發行說明](docs/releases)。

## 安裝

需要 Python 3.11+。解壓 `gitlab-workspace-kit-2.2.0.zip`，在 `workflow-kit/` 執行下列命令。從 BMAD 6 切換時，請在清除舊安裝後重建，或選擇新的目錄。

```powershell
python -X utf8 -B install.py --target C:\projects\MyProject
python -X utf8 -B install.py --target C:\projects\MyGroup --profile group
python -X utf8 -B install.py status C:\projects\MyProject --expected-version 2.2.0
python -X utf8 -B install.py rollback C:\projects\MyProject <交易路徑>
```

可用 `--profile repository` 明確指定單一 Repo。Group 使用共用 BMAD runtime，子 Repo 工作時傳入其明確路徑。已有外部 BMAD 時，安裝器保留原 runtime，並以 `status` 回報 `external`。隨附工具透過安裝根的 `.agents/gitlab-workspace-kit/run.py` 執行。BMAD 執行需要已安裝的 `uv`，隨附 Python 依賴由本機套件提供。Wiki 圖表發佈需要 Node.js 18+ 與本機瀏覽器。

## 選擇工作流程

| 要做的事 | 入口 |
|---|---|
| 選擇 BMAD 階段，或直接規劃、實作、驗證、查看進度 | `$wk-goal`、`$wk-plan`、`$wk-build`、`$wk-verify`、`$wk-project` |
| 問 Wiki、查原始碼、維護流程與需求或繪圖 | `$codebase-wiki` |
| 檢查分支差異中的缺陷或部署風險 | `$merge-reviewer`、`$release-reviewer` |
| 調整本次回覆或產物的呈現方式 | `$output-style` |

工作台提供 **開始明確變更**、**繼續既有工作**、**查看進度與下一步**。BMAD 預設將工作項目與計畫保存在 `_bmad-output/`。使用 `$bmad` 選擇 initiative，或用 `$bmad-agent-po` 查看 ticket board。`built` 表示待審查，`done` 表示已驗收。Build Auto 需明確選用、同步子代理及本機提交探測通過。GitLab 綁定交付由工作台確認實際成果。Reviewer 在 `review-reports/` 留下原生報告，恢復時沿用原 request、固定 SHA 和已存草稿。

## 工作台進階功能

GitLab Workspace 0.63.0 搭配本機 2.1.0 套件，可在 Skills 表單選擇已發布的前次審查。上版檢查可設定關聯 Repo 的目前與預計版本、部署和回滾順序。進階請求使用 ReviewLaunchRequest/v2，基本審查維持 v1。詳見[審查啟動協定](resources/workflow-kit/common/references/review-launch.md)。

Wiki 環境診斷可透過工作台執行，或從安裝根目錄執行 `python -X utf8 -B .agents/skills/codebase-wiki/scripts/doctor.py --root . --format json`。檢查不會修復檔案。業務流程、規則及需求在 Ingest 中維護。

## 從 2.0.0 或 1.x 升級

升級前先用原版本完成進行中的審查，保存原始請求及報告。2.0.0 可使用相同根目錄及 profile 升級。需要回復時使用安裝結果中的交易路徑，並先另存安裝後的本機修改。

2.0 移除 CommitReviewer、BA／SA／SD 文件產生、BA 邏輯驗證及 NotebookLM 匯出。使用原本的安裝目錄和 profile 執行安裝。安裝器會移除可核對的退役檔案，保留既有報告、Wiki、設定及執行紀錄。若受管檔案有本機修改，或退役技能目錄內有自建檔案，升級會停止。請先備份並處理衝突，再重新執行。詳見[升級與回滾說明](docs/releases/v2.0.0.md)。

## 維護

```powershell
python -X utf8 -B scripts/workflow-kit-sources.py
python -X utf8 -B scripts/test.py
```

完整回歸從本機 Git 取用[固定的歷史附件](test/fixtures/predecessors.json)，缺件時會指出所需的提交和路徑。日常建置使用現行快照。編修套件指引後，先以 `--freeze-workspace` 更新快照，再以建置器的 `--sync-installer` 更新受追蹤的安裝器。

來源檢查預設只讀固定附件，`--archives-only` 可明確指定同一模式。比較本機來源時使用 `--source-repo TOOL=PATH`，可重複提供。凍結候選時同時指定 `--freeze --candidate-source TOOL=SHA --source-repo TOOL=PATH`。跨 Repo 測試以 `WORKFLOWKIT_WORKBENCH_ROOT` 指定已編譯的 GitlabWorkSpace checkout。

聯合發版使用 `scripts/release_manager.py --workspace <工作區> plan`，以 `--version Repo=X.Y.Z` 指定各異動專案版本。只發布兩個 Reviewer、Wiki 和 WorkflowKit 時，加上 `--exclude-workbench`。若包含 GitlabWorkSpace，先提交一致的套件版本、鎖檔及發版目標。工作台 main CI 通過後，協調器會等待桌面驗收與正式 tag，再由 `resume` 核對發布結果。
