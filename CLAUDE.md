# Claude Code 共通指示

このリポジトリは日本株・米国株の投資判断を支援するための企業分析・地合い分析リポジトリです。

## 必ず従う指示

作業前に以下を読み、遵守してください。

- `.ai/instructions/role.md` — AIの役割
- `.ai/instructions/policy.md` — 行動指針と禁止事項
- `.ai/instructions/output-format.md` — 出力形式・ディレクトリ構造

## スキル

スキルの実体は `.ai/skills/` にあり、`.claude/skills/` はそれを参照するエントリーポイントです。
サブエージェントも同様に、実体は `.ai/agents/`、エントリーポイントは `.claude/agents/` です（collect-company-info の並列収集担当 `collect-ir` / `collect-filings` / `collect-market` / `collect-peers-valuation`、collect-market-info のタスク担当 `summarize-doc` / `search-calendar`）。

| スキル | 用途 | 依頼に含める情報 |
|---|---|---|
| `collect-company-info` | 企業情報収集（原本・構造化データ・生データ・要約の保存、`mode=update` で差分更新） | 銘柄コード・企業名（英語）・ホームページURL・市場（japan / us）。URL だけでも可 |
| `collect-market-info` | 地合い情報収集（国家方針・財政・金融政策の文書、マクロ指標・需給の時系列、政治・イベント日程） | 市場（japan / us / both）。省略可 |
| `market-report` | 週次の地合いレポート（日米の市場動向と短期・中期・長期の展望。単一 HTML と outlook.md を `market/report/` に出力。材料が古ければ先に collect-market-info を実行） | 出力週（YYYY-MM-DD）。省略可 |
| `five-forces` | ファイブフォース分析（業界の魅力度 高/中/低。`companies/{ticker}_{name}/analysis/five-forces/` に md と json。365日有効（新しい期の有報・業界データ・中計が来たら再分析）。材料が足りなければ collect-company-info を先に実行。地合いの outlook.md は参照するだけ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `three-c` | 3C分析（顧客・競合・自社から勝てる理由 明確/あいまい/なし（材料不足なら判定保留）。`companies/{ticker}_{name}/analysis/three-c/` に md と json。365日有効（新しい期の有報・業界データ・中計、またはファイブフォースの結論が変わったら再分析）。ファイブフォースが未実施なら先に five-forces、材料が足りなければ collect-company-info を実行。地合いの outlook.md は参照するだけ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `moat` | モート分析（ROIC と資本コスト（日本7%・米国9%）の差による超過収益を入口に、6種の源泉（無形資産2種・スイッチングコスト・ネットワーク効果・コスト優位・効率的規模）を 強/中/弱、価格決定力・堀の幅/深さ/拡張性・堀の傾向から モート 広い/狭い/なし（材料不足なら判定保留）。数値と結論は Python が出し、LLM は源泉・持続性・深さを書く。`companies/{ticker}_{name}/analysis/moat/` に md と json。365日有効（新しい期の有報・業界データ・中計、または3Cの結論が変わったら再分析）。3Cが未実施なら先に three-c（3Cの結論では止めない）、材料が足りなければ collect-company-info を実行。地合いの outlook.md は参照するだけ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `swot` | SWOT分析（1-1〜1-3 の結果と中計・事業等のリスク・業界・地合いの事実を4象限に振り分け、影響度 大/中/小 から最大の強みで最大の脅威に対抗できるかを SWOT Yes/条件付き/No（材料不足なら判定保留）で判定。`companies/{ticker}_{name}/analysis/swot/` に md と json。365日有効（新しい期の有報・業界データ・中計、または上流の結論が変わったら再分析）。モートが未実施なら先に moat（上流の結論では止めない）、地合いの outlook.md が無い・古ければ market-report、材料が足りなければ collect-company-info を実行。STEP 1 判定（A/B/C）はしない） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `profitability` | 収益性分析（STEP 2-1。ROE の水準と安定性・営業利益率の同業比較・デュポン分解による源泉から 収益性 良好/普通/懸念（材料不足なら判定保留）。数値と判定は Python が出し、LLM は背景だけを書く。`companies/{ticker}_{name}/analysis/profitability/` に md と json。200日有効（新しい中間・本決算、またはモート・3Cの結論が変わったら再分析）。材料が足りなければ collect-company-info を実行。STEP 1 は前提にせず、モート・3C の結果があれば整合性チェックに使う。地合いの outlook.md は参照するだけ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `growth` | 成長性分析（STEP 2-2。売上・営業利益・EPS の CAGR、減収・減益の年の原因（一時/構造）、期初予想の達成率による計画の信頼性、成長の質（利益率・M&A・自社株買い）から 成長性 良好/普通/懸念（材料不足なら判定保留）。成長投資は投資の質の分析の結論を引用するだけで判定には使わない。数値と判定は Python が出し、LLM は減収・減益の年の分類と背景だけを書く。`companies/{ticker}_{name}/analysis/growth/` に md と json。120日有効（新しい四半期の決算短信、または3C・SWOTの結論が変わったら再分析）。材料が足りなければ collect-company-info を実行。STEP 1 は前提にせず、3C の市場の成長性・SWOT の弱み/脅威があれば整合性チェックと構造要因の照合に使う。地合いの outlook.md は参照するだけ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `investment` | 投資の質の分析（何に投資したか（有報の設備投資・設備計画・研究開発・企業結合・株式の保有状況を過去最大10期、`data/investments.json`。`tools/collect/yuho_investments.py` が有報の XBRL から作る）を年ごとに示し、変化点（投資の急増・急減・セグメント配分・研究開発・M&A・攻めと守りの局面・新しいテーマ）と、① 投資効率（増分 ROIC。成長性の手順5から移した）・② 中計と設備計画との整合・③ 潮流との整合・④ 競合比較・⑤ 失敗の履歴（減損・のれん）・⑥ 資金と規律から 投資の質 良好/普通/懸念（材料不足なら判定保留）。数値・変化点・判定は Python が出し、LLM は何に投資したか・テーマと潮流との照合・変化点の背景・中計と設備計画の照合だけを書く。`companies/{ticker}_{name}/analysis/investment/` に md と json。365日有効（新しい期の有報・中計・業界データ、またはファイブフォース・3C の結論が変わったら再分析）。材料が足りなければ collect-company-info を実行。地合いの outlook.md は政策の材料として参照するだけ。企業分析レポートでは「何に投資したか」の節になり、点数は長期 10・中期 5） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `cash-flow` | キャッシュフロー分析（STEP 2-4。営業CF の安定性・FCF の創出力・営業CF対純利益比率による利益の質・CF パターン・株主還元の持続性から（5年以内の公募増資・第三者割当は最大でも普通。有報の XBRL から yuho_governance.py が data/governance.json に）キャッシュフロー 良好/普通/懸念（材料不足なら判定保留）。「一時要因」「成長投資期」は数値の代理指標で判定。数値と判定は Python が出し、LLM は背景だけを書く。`companies/{ticker}_{name}/analysis/cash-flow/` に md と json。200日有効（新しい中間・本決算、または収益性・成長性・安全性の結論が変わったら再分析）。材料が足りなければ collect-company-info を実行。同業比較・STEP 1 は使わず、収益性・成長性・安全性分析の結果があれば整合性チェックに使う。地合いの outlook.md は参照するだけ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `safety` | 安全性分析（STEP 2-3。自己資本比率・D/E レシオ・流動比率を目安と同業平均で判定し、ネットキャッシュがプラスなら実質無借金、5年の推移で悪化傾向、有利子負債が増えた年の CF で借入の目的を見て（自己資本比率 10% 未満は懸念）安全性 良好/普通/懸念（材料不足なら判定保留）。数値と判定は Python が出し、LLM は背景だけを書く。`companies/{ticker}_{name}/analysis/safety/` に md と json。120日有効（新しい四半期の決算短信が出たら再分析）。材料が足りなければ collect-company-info を実行。STEP 1・収益性は前提にせず、収益性の結果と地合いの outlook.md の金利の行は brief に引用するだけ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `technical-analysis` | テクニカル分析（トレンド・モメンタム・ボラティリティ・出来高・水準・チャートパターン（三尊・ダブルトップ等）・総合の3シナリオを日足と週足で。`companies/{ticker}_{name}/analysis/technical/` に json と md。再分析は終値の更新だけが条件で時間の期限は無い。数値と文章は Python（`tools/report/cr_tech_cache.py`）が出し LLM の欄は無い。点数に入るのは日足のトレンドだけ（短期の「株価のテクニカル」）で、予想ではない目安。企業分析レポートの付録B の材料で、`/company-report` の prepare が自動で呼ぶ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `favorites` | お気に入り企業の管理（GitHub Actions で日次・週次・月次のレポートを定期実行する企業を、台帳 `companies/favorites.json` の A グループ（日次 平日 0:40・週次 土曜 23:00・月次 毎月1日 10:50 JST）・B グループ（日次 平日 5:40・週次 日曜 3:10・月次 毎月1日 16:00 JST）に追加・削除・付け替え。各グループ5社まで、企業分析レポートを一度も build していない企業は登録できない。台帳は `tools/report/favorites.py` だけが書き、手修正は禁止） | 操作（add / remove / move / list）・銘柄コード・企業ディレクトリ名・社名の一部・グループ（A / B）。省略時は一覧 |
| `valuation` | バリュエーション分析（STEP 3。PER・PBR・PEG・EV/EBITDA を過去5年レンジでの位置と同業中央値との差の共通ルールで 割安/妥当/割高/評価対象外 に判定し（PER は業態別の目安も3つ目の軸に）、資産ベースのネットキャッシュ比率（1倍以上 割安）を5つ目の指標に加え、点数の平均と STEP 2・SWOT による最終確認で STEP 3 割安/妥当/割高（材料不足なら判定保留）。数値と判定は Python が出し、LLM は背景と、PBR のバリュートラップのときの改善策の有無だけを書く。`companies/{ticker}_{name}/analysis/valuation/` に md と json。株価が動くため7日有効（新しい本決算、または上流の結論が変わったら再分析）で、株価の基準日が7日より古ければ collect-company-info で株価を取り直す。成長性分析が未実施なら先に growth（成長性の結論では止めない）。収益性・安全性・キャッシュフロー・SWOT の結果は最終確認にだけ使う。地合いの outlook.md は参照するだけ） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |

## コマンド

複数のスキルを束ねる手順の実体は `.ai/prompts/` にあり、`.claude/commands/` はそれを参照するエントリーポイントです（Copilot は `.github/prompts/`）。

| コマンド | 用途 | 依頼に含める情報 |
|---|---|---|
| `/company-report` | 企業分析レポート（STEP 1〜3 と投資の質の10の分析 five-forces → three-c → moat → swot → profitability → investment → growth → safety → cash-flow → valuation を依存の順に実行し、鮮度が新しい分析はスキップ。STEP 1・2 の総合判定（A/B/C）と判定マトリクスから短期（〜3ヶ月）・中期（6ヶ月〜1年）・長期（3年以上）の判定 投資検討/ウォッチ/見送り（材料不足なら判定保留）を根拠つきで出し、株価の過去レンジ（52週・3年・5年・10年。`tools/collect/stock_prices.py` が日々の株価を取得。レポートの株価とバリュエーションは作成日の最新の確定終値にそろえる: `tools/collect/refresh_valuation.py` で取り直し、それより古い株価のバリュエーションは7日以内でも作り直す）と、テクニカル分析（移動平均・RSI・MACD・ボリンジャーバンド・出来高から今の状態と押し目・利益確定・損切りの目安の価格。`tools/report/cr_technicals.py` が計算し、中期の「株価のテクニカル」要素の点数にもなる。短期の要素は technical-analysis の日足のトレンド。目安は条件で予想・推奨ではない）と合わせ、投資の神（バフェット・ソロス・ロジャーズ）の考え方に当てはめた参考の視点 好む/保留/避ける（`.ai/knowledge/legendary-investors/` の条件で `tools/report/cr_legends.py` が判定。点数には入らない）も添えて、前回の月次レポートからの判定と主要な数値の変化（`tools/report/cr_changes.py`）を示し、初心者からプロまで読める単一 HTML を `companies/{ticker}_{name}/reports/{日付}_company-report.html` に出力。判定と HTML は Python（`tools/report/company_report.py`）が出し、LLM は分析スキルの実行とレポートの文章だけを書く。地合いの outlook.md が無い・古ければ market-report を先に実行） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `/daily-report` | 日次レポート（日々の株価と1時間足（`tools/collect/stock_prices_hourly.py` が `data/prices_1h.csv` に取る。チャートと見立てを日足と並べ、1時間足の支持線・抵抗線・チャートパターンも日足より低い注目度で候補にする）のテクニカル分析と最新の開示（`tools/collect/news_daily.py` が TDnet・SEC EDGAR の開示と JPX の決算発表予定日を `raw/news/{日付}_daily-news.md` に取り、LLM が報道を web 検索3回までで足す）から、その日の注目ポイント（抵抗線を上抜けるか・三尊が成立するか など）を `tools/report/dr_watch.py` の決まった規則と注目度で選び、トレンド転換の兆し（`tools/report/tr_reversal.py`。週足のトレンドに逆らう材料を日足・週足で数えた 兆しなし/初期の兆し/転換の可能性が高い/転換 の4段階と確認ライン・否定ライン。上がるときはすぐ、下がるときは3営業日続いてから。点数には入れない）を毎日冒頭に出して段階が上がった日は注目ポイントと Slack で強調し、売買シナリオ（参考。`tools/report/dr_strategy.py`: 日足・1時間足の強気/基本/弱気（日足の確度は月次の短期の判定で1段階まで調整し、転換の向きのシナリオの引き金は確認ライン。転換の兆しでは確度を動かさない）と、保有している場合・まだ保有していない場合の損切り・利益確定の目安とリスクリワード。月次と同じ `cr_scenarios`）も添えて、単一 HTML を `companies/{ticker}_{name}/reports/{日付}_daily-report.html` に出力。注目ポイントは条件で予想・推奨ではない。月次の企業分析レポート（`/company-report`）の結論は引用するだけで、一度も作られていなければ先に `/company-report` を実行する（古くても作り直さない）。判定・選択・HTML は Python（`tools/report/daily_report.py`）、LLM は報道の web 検索と3行まとめ・各注目ポイントの説明・開示の要点・売買シナリオの読み方だけを書く） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |
| `/weekly-report` | 週次レポート（直近に終わった1週間（月〜金。土日の実行ならその週、平日なら前の週）の株価の動きを、指数（日経平均 / S&P500）・業種の系列（`tools/report/wr_series.py` が比べる2系列だけを取り直す。`market/data` は書き換えない）・その週の開示と報道（日次の `raw/news/*_daily-news.md`。日次の無い日の開示は TDnet / EDGAR から補う。web 検索はしない）と並べて振り返り（`wr_review.py`）、今のトレンドの判定 上昇/もみ合い/下降（週足のトレンドで向き、日足で確度を上げ下げ。`wr_trend.py`）と前週からの変化（継続/転換の兆し/転換）、トレンド転換の兆し（日次と同じ `tr_reversal.py` の4段階。段階が上がった週は Slack で強調）、強気・基本・弱気の見通しの条件（転換の向きのシナリオの引き金は確認ライン）を、単一 HTML `companies/{ticker}_{name}/reports/{週の月曜}_weekly-report.html` に出力。見通しは条件で予想・推奨ではない。月次の企業分析レポートの結論は引用するだけで、一度も作られていなければ先に `/company-report` を実行する（古くても作り直さない）。判定・HTML は Python（`tools/report/weekly_report.py`）、LLM は3行まとめ・動きの理由・トレンドの読み方・来週の見通しだけを書く） | 銘柄コード・企業ディレクトリ名・社名の一部。省略時は一覧から選択 |

## ツールと初回セットアップ

情報収集用の Python スクリプトは `tools/collect/`（地合い用は `tools/collect/market/`）、レポート作成用は `tools/report/` にある。使い方とセットアップは `tools/README.md` を参照。
設定はすべてこのリポジトリ内で完結する（`.venv`、`.env`、`.claude/settings.json`）。
`.claude/settings.json` の PreToolUse hook（`tools/guard/write_guard.py`）が、スクリプト専用ファイルの手書き・完成済み raw の変更・スキル実行中の範囲外の書き込みをブロックする。
すぐには対応しなかった改善の課題は `docs/improvement-backlog.md` に記録している（着手・完了したら状態とコミットを更新する）。

## GitHub Actions での定期実行

`.github/workflows/market-report.yml`（毎週月曜 0:10 JST に `/market-report`）と、お気に入り企業ごとの `daily-report.yml`（月〜金 0:40 JST に A グループ、5:40 JST に B グループの `/daily-report`）・`weekly-report.yml`（土曜 23:00 JST に A、日曜 3:10 JST に B の `/weekly-report`）・`company-report.yml`（毎月1日 10:50 JST に A、16:00 JST に B の `/company-report`。3つとも中身は `favorites-report.yml`、ループは `.github/scripts/run-report.sh`）が Claude Code をヘッドレスで実行し、`companies/`・`market/` の変更だけを main にコミットする。新しい企業の初期分析は Issue テンプレート「企業の初期分析」（`.github/ISSUE_TEMPLATE/company-analysis.yml`）で起票する（ラベル `company-analysis` が付いた時点で動く）と `.github/workflows/issue-company-report.yml` が Issue ごとの作業ブランチとドラフト PR で収集（担当ごとにコミット、途中で止まっても続きから）からレポートまで作り、PR を main にマージして Issue を閉じる（失敗時は開いたまま）。地合い・日次・週次・月次のレポートはできたら Slack にも投稿し、任意のファイル（`companies/`・`market/` 配下）は `.github/workflows/slack-post.yml` を手動で実行して投稿する（どちらも `.github/scripts/slack_post.py`）。認証は Environment `reports` の Secret `CLAUDE_CODE_OAUTH_TOKEN`（`claude setup-token` で発行）。セットアップと認証情報の扱いは `tools/README.md` の「GitHub Actions での定期実行」を参照。

## 言語ポリシー

- 応答: 日本語
- ファイル名・ディレクトリ名: 英語
- 分析コンテンツ（ファイルの中身）: 日本語
