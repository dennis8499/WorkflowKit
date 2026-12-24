# SecurityReviewer 安全審查

## 安裝與使用

這組本機候選檔搭配 WorkflowKit 3.1.0 和 GitlabWorkSpace 的候選 VSIX。工作台的正式下載來源維持原版本。請在獨立的 VS Code 設定檔使用候選 VSIX，並選用未安裝舊版 WorkflowKit 的測試專案。若使用獨立 Skill，複製完整的 `security-reviewer/` 至專案的 `.agents/skills/` 即可。

將 WorkflowKit ZIP 解壓，在其中的 `workflow-kit/` 執行符合專案結構的一行。單庫指定 Git 根目錄，Group 指定多個 Git 子庫的共同上層。

```powershell
python -X utf8 -B install.py --target C:\projects\OrderService --profile repository
python -X utf8 -B install.py --target C:\projects\Team --profile group
```

在 Codex 使用下列任一形式。使用工作台時，從 Skills 選擇 SecurityReviewer 和入口 Repo，或在 MR 選擇複製提示詞或用 Codex CLI 安全審查。

```text
$security-reviewer Repo=OrderService
$security-reviewer Repo=OrderService 基礎分支=main 比較分支=feature/payment
$security-reviewer Repo=OrderService Commit=abc1234
$security-reviewer Repo=OrderService 路徑=src/Payment 深入審查=true 僅本機=true
```

- 只填 Repo 會固定當下已提交的 HEAD。兩個版本比較共同祖先到目標版本的差異。單筆提交對照第一父版本。路徑須為庫內相對路徑。
- 可指定庫內既有 Markdown 或 SARIF 告警，及同庫、同執行目錄中已通過收據驗證的歷史報告。除指定的告警檔外，未提交內容不在審查範圍內。
- 僅本機模式不查詢外部公告，仍需模型服務。其他模式只核對來源已確認公開的套件公告。缺少 Git 物件時須先在本機備妥版本。
- 每次完成只在入口 Repo 的 `review-reports/` 產生一份繁中 Markdown。報告區分已確認事項、待確認事項及查核缺口。修補與追蹤以建議呈現，不更動專案或建立外部工單。從工作台審查紀錄繼續會沿用原證據，重新審查會建立新請求。

## 報告如何整合 Codex Security 的 18 項參考流程

SecurityReviewer 使用目前模型和本機證據，不需要逐一安裝或啟動這些外掛 Skill。

| 參考流程 | 在同一份報告中的用途 |
|---|---|
| `security-scan`、`security-diff-scan`、`deep-security-scan` | 決定審查範圍、列出已檢查項目與缺口。深入模式再以政策、設定或測試交叉核對。 |
| `define-security-policy`、`threat-model`、`threat-model-visualize` | 摘要安全要求、信任邊界及有證據的元件關係，需要時在報告內畫圖。 |
| `finding-discovery`、`attack-path-analysis`、`triage-finding`、`validation` | 以防禦控制與既有告警為範圍，複核適用條件、影響與反證。保留待確認事項，不進行攻擊測試或可利用漏洞探索。 |
| `check-skills`、`resolve-dependency-alert` | 核對 Skill 權限、外部依賴、已採用的套件版本、既有公告及升級相容性。 |
| `assess-patch-risk`、`fix-finding`、`verify-fix`、`propose-security-hardening` | 評估改動與回歸風險，提出修補和強化方案，對已提供的修正查核其程式與測試證據。 |
| `track-findings`、`vulnerability-writeup` | 彙整證據、嚴重度、處置建議、追蹤編號及建議負責角色。所有追蹤內容均留在報告內。 |

## 重建候選 VSIX

開發時在 **隔離的 GitlabWorkSpace 原始碼副本** 操作，包含本次修改與新增檔案。以下命令會重新產生該副本內的離線檢查器。WorkflowKit 和 GitlabWorkSpace 在同一層時可用以下路徑。先在 WorkflowKit 執行 `scripts/build-workflow-kit.py` 與 `scripts/verify-release.py` 並確認通過。保持發行設定和正式的下載版本不變。

```powershell
python -X utf8 -B ..\WorkflowKit\scripts\export-status-helper.py --output resources\workflow-kit-status.py
npm.cmd ci --ignore-scripts --no-audit --no-fund
node scripts/run-validation.mjs package
```

產物在副本的 `dist/`。只使用同一次組建的 WorkflowKit ZIP 和候選 VSIX。離線檢查器核對實際檔案及安裝紀錄，版本號相同但內容不同的套件也會被拒絕。

## 整合驗證

用只含政策文件的拋棄式 Git 測試庫。最近兩筆提交都要有 `SECURITY.md`，第二筆修改該檔案。先在單庫或 Group 根使用上方命令安裝套件。從 GitlabWorkSpace 執行以下命令，修改變數為實際路徑。單庫將 `$repo` 設為 `$root`。解壓目錄請使用全新路徑。

```powershell
$root = 'C:\fixtures\Team'
$repo = Join-Path $root 'PolicyService'
$base = git -C $repo rev-parse 'HEAD~1'
$head = git -C $repo rev-parse HEAD
$unpacked = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
python -X utf8 -B -m zipfile -e dist\gitlab-workspace-0.64.4.vsix $unpacked
node scripts/verify-security-reviewer.cjs $root $repo $base $head (Join-Path $unpacked 'extension')
```

測試從 VSIX 讀取工作台模組，先核對安裝狀態，再依序驗證全庫、雙版本和單筆提交。三次請求分別檢查指定路徑、深入模式、僅本機、續作、重複完成與收據，後兩次也會比對前次報告。測試用固定草稿驗證資料流，不呼叫模型或真實 GitLab。
