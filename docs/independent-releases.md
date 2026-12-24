# 獨立發版與驗測證據

任一 Repo 都可用自己的版本、main CI 和 tag 流程發布。只改一個 Reviewer，其他四庫保持原版。WorkflowKit 要交付新內容時才更新來源快照。GitlabWorkSpace 需要新版整合包時才更新 `release-target.json`。單庫發版不必安裝協調器，也不必取得跨庫權杖。

## 選擇要發布的 Repo

以下在平層工作區根目錄以 PowerShell 執行。`Skills/<Repo>` 和 `Extensions/GitlabWorkSpace` 分組配置也可使用，請調整 `$manager`。版號只供示範，請依候選版本選一行 `plan`。

```powershell
$manager = 'WorkflowKit/scripts/release_manager.py'
python -X utf8 -B $manager --workspace . assess MergeReviewer
python -X utf8 -B $manager --workspace . plan --version MergeReviewer=0.30.2
python -X utf8 -B $manager --workspace . plan --version WorkflowKit=3.0.4 --use MergeReviewer=0.30.1
python -X utf8 -B $manager --workspace . plan --version GitlabWorkSpace=0.64.5 --use WorkflowKit=3.0.3
python -X utf8 -B $manager --workspace . plan --version MergeReviewer=0.30.2 --version WorkflowKit=3.0.4
```

- `assess` 離線比較本機已合併的最高穩定 tag 與工作樹，包括未提交及未追蹤變更。可用 `--base vX.Y.Z` 或完整祖先 SHA 指定基準。`review` 請檢視 `deliveryPaths`，`no-release-needed` 代表僅偵測到已知不影響交付的路徑。本機 tag 可能落後，建議不會自動決定升版。
- `--version` 可重複使用，只選取明列的 Repo。目標須為乾淨提交，包含遠端 main，版號高於已發布版本。未選取的工作目錄可缺席或保留本機修改。`--exclude-workbench` 仍可使用，未選工作台時可省略。
- `--use` 固定同一 GitHub 擁有者的正式 Release，核對標籤提交、清單、附件摘要與實際下載內容。可指定 Wiki（`code-base-llm-wiki`）、MergeReviewer 或 ReleaseReviewer 給 WorkflowKit，也可指定 WorkflowKit 給 GitlabWorkSpace。須同時選取直接使用者。同一 Repo 不能同時用兩種參數。
- 未選取也未指定的上游保留原正式快照。如果快照仍是本機候選，發版前須指定正式版本或一起發布。採用正式附件與沿用驗測結果分開判定，`--use` 本身不減少測試。
- `plan` 讀取 GitHub 並建立 `.release-evidence/<run_id>/plan.json`，不推送。核對目標、版本和 `use` 後才執行 `run <run_id>`。`status <run_id>` 只讀狀態。`resume <run_id>` 驗證既有計畫後續作。`run` 和 `resume` 可推送 main、建立 tag 並觸發發布。舊計畫保留原選取範圍。
- Wiki 發版前核對同一候選的 UAT。工作台需先提交一致的套件、鎖檔與發版目標。main CI 通過後，協調器等候同一 VSIX 的桌面驗收及手動 tag，之後用 `resume` 核對正式附件。

## 可沿用的範圍

| 來源 → 使用者 | 檢查與有效期 | 使用者仍執行 |
| --- | --- | --- |
| MergeReviewer → WorkflowKit | `review.own-impact/v1`，7 天。影響證據的來源不符 | 安裝、CLI、續作、取消及發布流程 |
| ReleaseReviewer → WorkflowKit | `review.release-inventory/v1`，14 天。API、設定及資料表變更清單 | 已安裝工具的流程、報告、回滾與完整性 |
| WorkflowKit → GitlabWorkSpace | `kit.repeat-install/v1`，7 天。相同輸入重裝不再次套用 | 正式 GitHub 下載、兩種模式首次安裝、狀態、Skills、快取及桌面驗收 |

正式證據由上游成功的 GitHub Actions push 產生。`release-evidence-<SHA>-<attempt>` 僅含 `release-proof.json`，保存 14 天。接收端核對允許的 `dennis8499` Repo、workflow、main 或對應 tag、提交、執行與重試編號、時間、Windows 和 Python 3.14、案例 ID 及檔案 SHA-256。只有實際成功的指定案例可用。改變斷言時須更新兩端的案例版本，舊證據不再適用。

WorkflowKit 額外比對內嵌 ZIP 和兩種安裝內容的每個檔案。任何 overlay 差異都要重跑。正式版須有相符的標籤與附件。開發中乾淨的候選只可對應同一提交的 main 驗證。Wiki 有專屬安裝整合，保留完整測試。

WorkflowKit 可在 GitHub Actions 設定唯讀 `RELEASE_EVIDENCE_TOKEN`，權限僅需上游 Actions 和 Contents 讀取。未設定時，3.14 的 push 嘗試使用該工作的預設權杖。沒有權限、缺件、逾期、服務不可用或環境不符就執行原案例。正式來源與固定摘要或提交衝突時停止。設 `RELEASE_REUSE=0` 可要求全部重跑。日誌的 `skipped 'reused ...'` 可回查來源和提交。

## 本機預檢

在有兩個 Reviewer checkout 的開發環境，可先產生單一案例的收據。這是選用流程。以下讀取本庫現有快照，從各 Reviewer 的已提交 Skill 建置並逐檔核對正式 ZIP。兩個 checkout 的 HEAD 須與快照相符才會命中。

```powershell
$proof = Join-Path $env:TEMP 'reviewer-proof'
$src = 'WorkflowKit/resources/offline-tools'
$pins = (Get-Content -Raw "$src/source-snapshots.json" | ConvertFrom-Json).sources
python -X utf8 -B MergeReviewer/scripts/verified_tests.py --preview-dir $proof --preview-archive "$src/sources/$($pins.'merge-reviewer'.filename)"
python -X utf8 -B ReleaseReviewer/scripts/verified_tests.py --preview-dir $proof --preview-archive "$src/sources/$($pins.'release-reviewer'.filename)"
$env:RELEASE_PREVIEW_DIR = $proof
try {
    python -X utf8 -B WorkflowKit/scripts/test.py
} finally {
    Remove-Item Env:RELEASE_PREVIEW_DIR
}
```

本機收據只供同環境開發預檢，24 小時內有效。CI 和 GitHub Actions 忽略該目錄。上游完整回歸、模型評分、Wiki UAT、工作台桌面驗收各自保留。
