# fastdxf の開発方針

2026-12-01 調査。最初の用途には、大きな DXF から解析・変換に使う座標を Python に取り出す処理を推す。まず `fastdxf.read_lines(path)` でモデル空間の線分を一括取得できるようにする。編集と保存には本物の `ezdxf.Drawing` を使い続けられる。既存コードの `readfile()` 自体を高速化する案も、同じ図面で効果を見積もった。

この調査を基に rc1 で `read_lines()` を実装した。v0.1.0 正式版では、既存の ezdxf スクリプトで `readfile()` から編集・保存まで実行したときの互換性と速度も判定する。実装順と合格基準は [v0.1.0 実装計画](implementation-plan.ja.md) にまとめた。

## ezdxf はどこで時間を使うか

調査対象は PyPI の安定版 1.4.5 と同じリリースのソース（`84ae3197`）。通常の wheel にはベクトル、行列、B-spline、三角形分割などの Cython 拡張がある。ASCII DXF の読み込みから問い合わせまでは次の経路を通る。[リリース](https://pypi.org/project/ezdxf/1.4.5/)・[C 拡張の一覧](https://github.com/mozman/ezdxf/blob/v1.4.5/setup.py#L16-L36)

| 処理 | 1.4.5 の実装と高速化の余地 |
|---|---|
| ファイル → タグ | `readfile` は ASCII と Binary を判別する。ASCII は文字コードを決め、`ascii_tags_loader` がコード行と値行からタグを生成し、`tag_compiler` が数値や頂点に変換する。必要な型と属性だけを取り出す用途なら、数値化する値を減らせる。[入口](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/filemanagement.py#L98-L189)・[タグ処理](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/lldxf/tagger.py#L249-L344) |
| タグ → 編集可能な図面 | `load_dxf_structure` がセクションとレコードにまとめ、`load_and_bind_dxf_content` が `ExtendedTags` 経由で図形等を生成し、`EntityDB` に登録する。さらに所有関係、レイアウト、読み込み後の参照を解決する。字句解析だけを置き換えても、この仕事は残る。[loader](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/lldxf/loader.py#L134-L157)・[Drawing の構築](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/document.py#L337-L488) |
| 図面 → 問い合わせ結果 | `modelspace().query("LINE")` は構築済みレイアウトを走査して一致したオブジェクトをリスト化する。単発抽出は読み込み中に選別できる。反復検索向けには、同じ図面で使い回す型・レイヤー索引が候補になる。[BaseLayout.query](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/layouts/base.py#L74-L78)・[EntityQuery](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/query.py#L114-L137) |
| 編集 → 保存 | `Drawing.write` は保留中の変更を反映し、管理情報を更新して各セクションを出力する。単純な R12 の新規作図には、図面全体を構築せずに直接書く公式の `r12writer` もある。書き出しを製品化する際の比較対象は用途で異なる。[保存処理](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/document.py#L571-L648)・[r12writer](https://ezdxf.readthedocs.io/en/stable/addons/r12writer.html) |

## 同じ線分配列を作る実験

入力パスから、モデル空間に直接置かれた `LINE` の始終点を、図面順の `float64[N, 2, 3]` として Python で受け取るまでを測った。ブロック参照は展開しない。全方式で全要素のビット列と順序を照合した。

| 入力（ASCII DXF） | LINE 数 | 通常の ezdxf | iterdxf 逐次 | iterdxf 索引込み | dxf-rs | 専用 Rust 試作 |
|---|---:|---:|---:|---:|---:|---:|
| 合成 R12・2.97 MB | 50,000 | 1,650.24 | 1,416.21 | 1,594.33 | 131.59 | 14.74 |
| 公式サンプル R2018・0.18 MB | 136 | 25.03 | 10.63 | 13.95 | 6.70 | 1.71 |
| 手元の混在図面 A・R2010・7.54 MB | 11,556 | 2,073.45 | 1,001.50 | 870.12 | 192.33 | 15.58 |
| 手元の混在図面 B・R2018・2.17 MB | 2,039 | 382.08 | 227.39 | 184.08 | 44.62 | 6.74 |

単位は ms。Linux x86-64、Core i9-13900H、CPython 3.12.3、ezdxf 1.4.5（C 拡張有効）、NumPy 2.5.5、rustc 1.93.0。各方式を1回ウォームアップし、実行順を回ごとにずらした5回の中央値。毎回ファイルを開き直し、OS のファイルキャッシュは温まった状態。Python の import、コンパイル、正解照合は計測外。Rust の2方式は子プロセスの起動、座標の標準出力転送、NumPy ビュー生成まで含む。MB は10進表記。公開サンプルは [wipeout_door.dxf](https://github.com/mozman/ezdxf/blob/v1.4.5/examples_dxf/wipeout_door.dxf)。

- **通常の ezdxf** は `readfile → modelspace().query("LINE") → np.fromiter`。**iterdxf** は公式の ASCII 用部分読み込みで、`modelspace(types=["LINE"])` と、索引を作る `opendxf` の両方を比較した。どちらも要求した図形を Python オブジェクトとして返す。[iterdxf](https://ezdxf.readthedocs.io/en/stable/addons/iterdxf.html)
- **dxf-rs** は既存の Rust クレート `dxf 0.6.2` で `Drawing::load_file` を呼び、線分を取り出した。**専用試作**はファイル全体をバイト列として読み、最初の `ENTITIES` 終端までを走査し、該当する座標を直接出力する。未選択の図形の属性検証、編集用のハンドル解決、保存は行わない。[既存クレートの API](https://docs.rs/dxf/0.6.2/dxf/struct.Drawing.html)・[試作のソース](../benchmarks/line_scan.rs)

混在図面 A では、通常の ezdxf の 2,073 ms のうち、読み込み後の問い合わせと配列化は 17 ms だった。検索だけを速くしても、初回抽出の大半を占める 2,056 ms の読み込みが残る。既存の dxf-rs を使うだけでも 192 ms まで短縮でき、必要な線分を直接取り出すと 15.6 ms だった。一方、繰り返し編集するアプリでは読み込みが1回で済むため、読み込み済みの図面に対する問い合わせを別の条件で測るべきである。

合成5万本の `readfile` 自体は 1,588 ms。そのうちタグの生成・型変換・構造化を含む `load_dxf_structure` が 583 ms（37%）、図形等の生成・登録を担う `load_and_bind_dxf_content` が 847 ms（53%）だった。ほかの時間を一定と仮定すると、前者を丸ごとゼロにしても読み込み高速化は約1.58倍が上限になる。これは段階別の中央値からの概算で、Rust 化の実測倍率ではない。編集可能な `Drawing` を保ってさらに速くするには、Python タグの大量生成と図形の生成・登録の両方に踏み込む必要がある。

### 速度試験の4件が通っても、モデル空間の判定には反例がある

モデル空間、ペーパー空間、ブロック定義に1本ずつ線を置いた R2010 ファイルで、ペーパー空間の線からグループコード `67` だけを取り除き、所有者ハンドル `330` を残した。通常の ezdxf はモデル空間に1本、ペーパー空間に1本と判定した。逐次版の iterdxf と専用試作はモデル空間に2本を返した。通常の ezdxf は既知のモデル・ペーパー空間の所有者を優先し、該当しない場合に `67` を参照する。この入力を最初の製品実装の回帰ケースにする。速度試験での一致は、空間判定全般の互換性を保証しない。[ezdxf の所有者判定](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/sections/entities.py#L66-L104)・[iterdxf の判定](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/addons/iterdxf.py#L319-L356)

## 実装方式の選択

| 必要な機能 | 選ぶ方式 | 判断理由 |
|---|---|---|
| 大きな図面の抽出・集計 | 専用 Rust リーダーと NumPy の一括 API | 選別、数値変換、配列生成を一度に行える。図形ごとの Python 呼び出しを避けられ、今回最も速度差が出た。 |
| 多くの図形型を早く扱う | dxf-rs を包む実装も比較対象に残す | 手元の4件では端点配列が一致した。一方、0.6.2 には未対応の図形を読み飛ばす実装とテストがある。元図面を編集・再保存する基盤に採用するには、未知データの保持を別に設計する必要がある。[該当する実装](https://github.com/ixmilia/dxf-rs/blob/9ebb1013110ecc3c1b62f557d4e60bb0bec59d10/src/entity.rs#L640-L657) |
| 既存の ezdxf スクリプトをそのまま高速化 | 本物の `Drawing` を返す互換経路を別に試作 | Rust で生成したコンパイル済みタグを `Drawing.from_tags` に渡す実験から始められる。内部 API のため対応する ezdxf 版を固定し、未対応の版・形式は公式の `readfile` に委譲する。評価対象は既存スクリプトの問い合わせ・編集・保存まで。[Drawing.from_tags](https://github.com/mozman/ezdxf/blob/v1.4.5/src/ezdxf/document.py#L352-L384) |

Rust の汎用読み書きには `acadrust` も候補になる。ASCII/Binary、レイアウト、テーブルを扱うため、編集機能を始める段階で同じコーパスを通して比較する。メッシュ専用の `dxf-io` は `3DFACE` / `SOLID` から NumPy に渡す先例であり、この用途に広げる際の比較対象になる。両者の速度は今回の表には含めていない。[acadrust](https://docs.rs/acadrust/0.6.9/acadrust/)・[dxf-io](https://pypi.org/project/dxf-io/)

## 初期調査で提案した開発順序

1. **最初の PR は `read_lines` を1本通す。** Rust コアに ASCII のレコード走査、モデル・ペーパー空間の所有者照合、`LINE` の復号を実装する。Python 側は PyO3 と maturin を使い、`fastdxf.read_lines(path)` から読み取り専用の `float64[N,2,3]` を返す。始点・終点は WCS、該当なしは `(0,2,3)`、順序は ezdxf のモデル空間に合わせる。Rust 処理中は GIL を解放し、所有する最終バッファを NumPy に渡す。対象形式外は明示的なエラー、または利用者が指定した ezdxf 経路で同じ配列を返す。破損時の修復は明示的に選ぶ。[PyO3](https://pyo3.rs/main/parallelism)・[rust-numpy](https://docs.rs/numpy/latest/numpy/convert/trait.IntoPyArray.html)
2. **まず実図面で速度と正しさを固定する。** 初期の対象を ASCII R12 と R2007 以降から選び、版ごとに検証済み範囲を記録する。モデル・ペーパー・ブロックの線、所有者と `67` の不整合、2D の Z 省略、負値、空結果、CRLF、壊れたタグを含める。全行・全座標・順序の差分をゼロにする。性能目標案は 2 MB 以上の代表混在図面で、配列を受け取るまでを各図面で速い方の iterdxf 経路の5倍以上とする。別プロセスでピーク RSS を測り、入力・出力配列・索引が各々どれだけメモリを使うか確認する。小図面、初回、反復検索、Binary は別に集計する。
3. **利用頻度で図形と問い合わせを増やす。** `layer=` フィルターと `CIRCLE`、`ARC`、`LWPOLYLINE` を候補にする。可変長ポリラインは頂点配列と図形ごとの開始位置を返し、bulge、始終幅、閉じフラグ、標高、押し出し方向を保持する。OCS の生値と WCS 変換を API で明示する。古い DXF の日本語レイヤーには `$DWGCODEPAGE=ANSI_932`、R2007 以降には UTF-8 の試料を加える。同一ファイルへの反復検索が多い場合に、開いた文書が所有するバッファと型・レイヤー別の位置索引を導入し、初回構築コストも計測する。[LWPOLYLINE](https://ezdxf.readthedocs.io/en/stable/dxfentities/lwpolyline.html)・[文字コード](https://ezdxf.readthedocs.io/en/stable/dxfinternals/fileencoding.html)
4. **展開・作図・編集を個別の機能として評価する。** ブロック展開を追加する際は入れ子の `INSERT`、回転・非一様スケール、`ATTRIB`、配列挿入を検証する。新規一括作図は NumPy 入力の writer を `r12writer` と比較する。既存図面の編集保存は、未知図形・未知セクション・XDATA・XRECORD・ハンドル参照を含む図面で、既知要素を1件だけ変更して再読込する。未変更レコードの保持と参照整合を検証して、対応できる編集単位を広げる。Binary 読み込み、`recover`、描画や文字の境界計算にも、それぞれ独立した入力と正解を用意する。[INSERT](https://ezdxf.readthedocs.io/en/stable/blocks/insert.html)・[上流の統合テスト](https://github.com/mozman/ezdxf/tree/v1.4.5/integration_tests)

rc1 の判定には、利用者がインストールした wheel から `read_lines` を呼び、所有者判定の反例を含む差分テストと実図面での速度目標を通す条件を採用した。[wheel の測定結果](wheel-benchmark.ja.md)

## 再計測

Python 3.12、Rust と Cargo、uv がある環境でリポジトリのルートから実行する。合成 R12 は一時ディレクトリに生成される。既存図面は追加引数で指定する。手元の混在図面2件はリポジトリに同梱していない。出力には入力・座標配列の SHA-256 と段階別の中央値が含まれる。[計測スクリプト](../benchmarks/compare_lines.py)・[dxf-rs 比較実装](../benchmarks/dxf-rs-check/src/main.rs)

```bash
curl -fL https://raw.githubusercontent.com/mozman/ezdxf/84ae31976940f99e6d5f4d3b2e9131da02b574fe/examples_dxf/wipeout_door.dxf -o /tmp/fastdxf-wipeout-door.dxf
OPENBLAS_NUM_THREADS=1 uv run --no-project --python 3.12 --with 'ezdxf==1.4.5' --with 'numpy==2.5.5' python benchmarks/compare_lines.py --with-dxf-rs /tmp/fastdxf-wipeout-door.dxf
```
