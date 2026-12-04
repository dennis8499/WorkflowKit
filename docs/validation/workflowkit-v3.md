# WorkflowKit v3 功能與交付驗證

本次執行依核准的 v3 計畫，以 `9b61c56455f2def77d579c51983c252dae9815a5` 為基準。開工時六個相關工作樹均無未提交變更。套件保留 1.13.1 的版號、installer API 2 與 status API 1。候選與正式來源的身分由提交、附件名稱及 SHA-256 綁定。

| 來源 | 提交 | 候選附件 SHA-256 |
|---|---|---|
| Codebase Wiki | `ff0ee3ff8e5a7359cbd7d6086d63d914a8fda292` | `a40ec771f35e28dfa0e4f519383397fd94e896ca7497eee289a5d12f4e584867` |
| MergeReviewer | `1d36efc22730c7ca25bb1b2e9c7972a764c760ba` | `3501925b1b6e06a8e5de2a8d3351815322bcb93c4e30f7f109c63f230fa39c33` |
| ReleaseReviewer | `aa410602cccbfd13289e046d4438ffdae6e8716d` | `a19300350f447cc29afccabe5f87093adddb7b404f3c59c149ae13f5421dde97` |

## 功能對照

| 入口或能力 | 可觀察行為與對應驗證 |
|---|---|
| `wk-goal`、`wk-plan`、`wk-build`、`wk-verify`、`wk-project` | 驗證入口和原生目標均可解析，工作台三個操作沿用同一份 registry。外部 BMAD 依實際裝設的 Skill 啟用，Build Auto 需符合原先的能力條件。`test_installed_skill_routes_resolve_in_each_profile`、`test_external_profiles_keep_the_router_but_do_not_claim_verified_native_capabilities` |
| 29 個原生 BMAD Skills | 兩種內建 profile 均逐檔核對來源，總共 39 個入口均有 `SKILL.md`。涵蓋 analyst、architect、dev、pm、ux-designer，及 planning、build、verify、help、進度和自訂階段。原生 renderer 與外部安裝受 `test_bundle_defaults_config_render_and_user_state_survive_upgrade_and_rollback`、`test_external_install_profile_switch_repeat_and_rollback_preserve_every_byte` 保護。 |
| `output-style` | 明確啟用，模式只調整呈現。原生證據、審查欄位和確認紀錄依原工作流程交付。`test_packaged_style_requires_explicit_selection_and_preserves_manual_invocation` |
| Wiki 的 query、ingest、lint、functional exploration、audit、archaeology、ADR、synthesis、BA/SA/SD、NotebookLM export、visualize | 驗證能力宣告、來源檔與兩種 profile 的套件連結。已安裝新版 Wiki 以相同寫入 helper 更新頁面、索引與日誌，遇到較新的使用者編輯會拒絕套用。圖表驗證沿用 Archify 測試。`test_installed_wiki_transaction_preserves_page_index_log_and_stale_user_edits`、`test_visualization_capability_is_installed_for_group_and_repository_profiles` |
| `commit-draft`、`mr-precheck` | 實際執行兩種原生模式，核對報告、退出碼和安裝前後內容。`test_both_profiles_run_both_native_modes_with_saved_report_exit_codes` |
| `merge-repo` | 固定範圍、SHA、原生草稿與報告收據。兩種 profile 的 Git index 和本機修改皆有案例。`test_v3_branch_reports_preserve_index_and_saved_modifications_in_both_profiles`、`test_installed_frozen_snapshot_survives_source_gc_and_preserves_pending_confirmations` |
| `release-review` | 驗證 API、設定檔及資料表的固定來源證據與待確認欄位。上游原生測試涵蓋既有 v3 工作和固定新增清單。`test_installed_release_inventory_records_api_config_and_table`、`test_legacy_v3_session_finishes_with_its_original_seven_categories` |
| `ba-verification` | 兩 ABI 使用固定 wheelhouse 建立已簽章環境，在安裝後 runner 實跑標準庫、Z3、Hypothesis 與 CrossHair。`test_tool_timeout_keeps_the_baseline_and_other_engine_results` 保護逾時時的有效證據。 |
| 共同 runner、綁定審查、唯讀檢查及狀態匯出 | 驗證保留 argv、cwd、退出狀態與原 request。快取狀態工具界限為 16 MiB。`test_preserves_child_arguments_cwd_output_and_exit_code`、`test_readonly_actions_create_no_files_and_preserve_mtimes`、`test_cached_legacy_status_attests_the_bytes_read_by_the_verifier` |
| 建置、安裝、狀態、重裝、失敗復原和回滾 | 由同一份來源清單驗證固定資產、套件與安裝器。歷史附件先驗 Git 提交與 SHA-256。交易矩陣比較使用者內容、已保存的工作與 Git 狀態。`test_real_predecessors_upgrade_repeat_and_rollback_from_versioned_fixtures`、`test_missing_or_changed_historical_blob_fails_before_execution` |
| 正式來源推廣、發行證明與鏡像 | 候選與同號正式附件各自保有位元組身分。正式來源需包含核准候選並符合發布附件摘要。CI proof 比對提交與封裝的安裝器。`test_newer_formal_descendant_promotes_candidate_from_the_exact_checkout`、`test_official_fixture_rolls_to_verified_git_history_on_next_freeze`、`test_release_proof_rejects_uncommitted_installer_bytes` |

## 已取得的執行證據

- 三個候選上游共 35 項針對性測試通過。來源快照 13 項、歷史附件 2 項、發行 CI 28 項和兩項正式升格及附件輪轉驗證通過。兩個 Python ABI 均用固定 Git 提交重建 1.3.4 的安裝包並完成遷移。用來重跑的歷史提交與 73 件附件的摘要可查[前版索引](../../test/fixtures/predecessors.json)。
- GitlabWorkSpace 0.59.0（`76882a65c9c102f73d0669574f84347697c16fa9`）的已編譯 Host 已用最終候選驗證 Group 與 Repository 的安裝、重裝和快取重開。兩種 profile 各核對 53 個 MergeReviewer 檔案及 37 個 ReleaseReviewer 檔案。測試使用本機發行傳輸替身，範圍為 Host 模組與安裝流程。封裝位於 `.tmp/wk-v3/final-candidate/dist`，收據位於 `.tmp/wk-v3/final-candidate/verification/host`。
- BA 兩個 Python ABI 的環境檢查均為 `ready`，分析均已完成。Z3 各檢查 11 個目標，Hypothesis 與 CrossHair 各檢查 2 個。3.14 首次 CrossHair 達到 30 秒上限並保存部分分析，重跑同一固定文件與模型後完成，兩份收據皆保留。
- 以 1.13.1 的實際封裝比較，Group 的常用指引從 8,535 降為 2,335 UTF-8 bytes，Repository 從 8,182 降為 2,319。數字包含安裝根的管理指引及其 `profile.md`。移除重複附件、停用的來源 ZIP 及舊 Model Routing 紀錄後，專案工作樹淨減約 1.27 GiB。73 件舊測試附件移出前均完成摘要核對，歷史 Git 物件保留。
- 1.13.0 及原始 1.13.1 均已在最終候選完成 Python 3.11 與 3.14 的兩種 profile、兩種 BMAD 模式實物升級、重裝與回滾。21 個歷史版本在兩個 Python ABI 均有最終包遷移通過紀錄。回歸比對前版檔案、使用者 Wiki、報告、設定、Git refs、已暫存內容及工作樹修改。

### 模型分流

2026 年 12 月 4 日，以三個高推理設定模型、三種指引配置與 11 個合成案例執行兩輪，共 198 筆回答。兩輪均在最終規則下達成判準，零相對基準退步，也沒有任何判準被三個模型同時漏掉。候選組每輪各有 32／33 案符合該案全部判準，剩餘的回答均為同一個模型的 ReleaseReviewer API 證據。原始摘要與重評並存。重評修正了三種字面誤判，並以單元測試核對入口、交付物與實際指引讀取。證據在 `.tmp/wk-v3/model-adjudication.json`。

以每個模型會話各計一次，兩輪的基準組共使用 1,786,889 個輸入 token，候選組共 1,327,953 個，約減少 26%。兩者均包含快取輸入及工具往返。

### Wiki 圖表的 Windows 關閉檢核

原始 1.13.1 和首輪候選均通過圖表產生及靜態檢查，並在確認本機瀏覽器退出時得到 `viewer/temp-cleanup-incomplete`。隔離探查量到 Chrome 約 24 秒後以代碼 0 退出。修正將既有 WorkflowKit overlay 的 Windows 關閉等待由每階段 5 秒調整為 30 秒，並保留退出確認和無法安全清理時的收據。延遲退出及兩種 profile 的摘要綁定均有先失敗後通過的測試。最終候選在 Python 3.11 與 3.14 都由真實 Chrome 完成圖表產生、重跑、發布、驗證與 profile 清理。收據位於 `.tmp/wk-v3/final-candidate/verification`。修正只涉及圖表執行和對應的摘要，模型實跑讀取的指引位元組一致。

### 獨立複核

獨立程式碼審查與交付驗收均通過。程式碼審查核對了歷史版本預期、候選 ZIP 指引內容、建置失敗時的輸出、未來正式附件及評分器的讀取與完整性。交付複核另驗證歷史附件的 Git 物件、兩個 Python ABI 的安裝器和 payload、Host registry，以及 Wiki 交易保留的原始頁面、索引和人工日誌。

### 完整回歸紀錄

Windows Python 3.11 和 3.14 各通過 47 組回歸，共 94 組，無未解的失敗。跨候選版保留可追溯的測試紀錄，封裝內容相關的測試以最終包重新執行。合併索引及各組收據路徑位於 `.tmp/wk-v3/final-candidate/matrix-records.json`。本機帳號無法建立符號連結，對應測項依平台條件略過，Windows reparse attribute 檢查已通過。

Python 3.11 的舊版遷移測試曾在長度 262 至 268 字元的備份路徑停止。共用測試掃描器改用 Windows 延伸路徑讀取，深層備份檔內容與相對路徑的回歸通過兩個 Python ABI。3.11 的中斷交易復原及 1.8.0、1.9.0 各四種配置也用最終封裝重跑通過。兩個 ABI 的中斷發布測試直接對交付安裝器注入錯誤。執行環境暫停時的逾時均有通過的補驗。

## 候選交付物

本機交付使用 Python 3.14 依 CI 的 canonical cell 封裝。封裝內的安裝器、單檔安裝器與工作樹中受追蹤的安裝器已逐位元組比對。候選來源的發行檢查要求正式來源先完成升格，本次為本機候選。

| 附件 | bytes | SHA-256 |
|---|---:|---|
| `gitlab-workspace-kit-1.13.1.zip` | 36,294,028 | `ba23f8db43220af1fd15ed778032d8b8c980bb1e925a44997f67468aebe5cbe4` |
| `workflowkit-installer-1.13.1.py` | 15,645,648 | `24d6fdfee8390ca4b5f79f30fa032a244572dac2156f1c5d9be7d0d69779a874` |

## 可重跑的驗證入口

以 `python -X utf8 -B scripts/test.py` 執行 Windows Python 3.11／3.14 的本機矩陣。以 `scripts/evaluate-skills.py --baseline <zip> --candidate <zip> --output <evidence>` 跑三個模型與三種指引配置的合成分流案例。評分使用結構化決策和可核對的指引讀取軌跡，原生安裝後功能由對應的工具測試驗證。
