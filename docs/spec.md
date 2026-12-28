# nomad-assets 改修仕様書

最終更新：2026-12-28
対象リポジトリ：https://github.com/oblivionmgd/nomad-assets （このあと `NOMAD-VRC/nomad-assets` へ移す）

この仕様書は、Claude Codeで `nomad-assets` だけを直すためのもの。

## 1. 目的

`flyers/` に画像を1枚足すだけで、VRChatワールド内のフライヤーが切り替わる状態を、安全に保つ。
今は人が画像を足している。将来は告知Botが足す。どちらでも同じように動くこと。

## 2. 作業の範囲

**やること**

- `scripts/build_site.py` の改修
- `.github/workflows/pages.yml` の改修
- テスト、README、`.gitignore` の追加
- この仕様書を `docs/spec.md` として置く

**やらないこと**

- 告知Bot（BookingBot）の実装
- ワールド側のスクリプト（NomadFlyerLoader）の修正
- フライヤー画像の自動生成
- タイテ表示の実装（`timetables/` は今のまま残す）
- リポジトリの移管、GitHubの設定変更、secretの登録（人がやる。8章）
- 既存の画像の削除、改名、Git履歴の書き換え

## 3. 変えてはいけないもの

ワールドには画像のURLが埋め込まれる。URLが変わると、ワールドの上げ直しになる。

- 公開パス：`/flyers/latest.png`、`/flyers/<元のファイル名>`、`/manifest.json`、`/latest_flyer.txt`、`/timetables/latest_dj.txt`、`/timetables/latest_vj.txt`
- `manifest.json` に今あるキーの名前と意味
- `latest.png` は、リダイレクトではなく画像ファイルそのものを返す（VRChatの画像読み込みはリダイレクトを許可しない）
- GitHub Pagesの標準ドメイン（`*.github.io`）を使う。独自ドメインにしない（VRChatの許可リストから外れるため）
- ビルドが失敗したときは公開しない。前回公開した画像がそのまま残る

## 4. 今の動きと問題

2026-12-28に、手元のコピーで `build_site.py` を動かして確認した。

| 入力 | 今の動き | 直したあと |
|---|---|---|
| `20260830.png`（正しい名前） | `latest.png` になる | 同じ |
| `20260830_v2.png` | 元の画像より優先される | 同じ |
| `20269999.png`（存在しない日付） | `latest.png` になってしまう | エラーで止める |
| `2027-02-06.png`（名前のまちがい） | 何も言わずに無視する | エラーで止める |
| 壊れた画像 | Pythonの例外で止まる | ファイル名と理由を出して止める |
| 透明部分のある画像 | 透明のまま出す | 不透明にする |

ほかの問題：

- 公開が終わったかどうかを、Botが確かめる方法がない
- 失敗しても、GitHubを見に行かないと気づけない
- READMEがなく、使い方が人の頭の中にしかない
- `.DS_Store` がコミットされている

## 5. 要件

### 5.1 ファイル名

形式は `YYYYMMDD.png` または `YYYYMMDD_v2.png`。日付は**開催日**（投稿日ではない）。

- 拡張子は `png` `jpg` `jpeg`。大文字と小文字は区別しない
- 版の番号は1以上の整数。番号なしは0として扱う
- 実在する日付だけを認める
- ビルド日から180日より先の日付はエラーにする（年の打ちまちがい対策）
- `flyers/` の中に形式外のファイルがあればエラーにする。`.` で始まるファイルは無視する
- サブフォルダは無視する

### 5.2 最新の選び方

今の順番を保つ：日付が新しいもの → 版の番号が大きいもの → PNG。

### 5.3 `latest.png` の作り方

- PNG、RGB（アルファなし）で出す
- 透明部分は黒 `#000000` の上に合成する
- EXIFの回転を反映する
- 縦横どちらかが2048pxを超えたら、比率を保って縮める。小さい画像は拡大しない
- 縦横比が3:4でないとき（誤差1%を超えるとき）は警告を出す。止めない
- 出力が32MBを超えたらエラーにする

2048pxと32MBは、VRChatの画像読み込みの上限。
参考：https://creators.vrchat.com/worlds/udon/image-loading/

元の画像は、加工せずに `/flyers/<元のファイル名>` で公開する。

### 5.4 `manifest.json`

今のキーはすべて残し、次を足す。

| キー | 中身 | 例 |
|---|---|---|
| `sourceFile` | 選ばれた元ファイルの名前 | `20270206_v2.png` |
| `sourceSha256` | 元ファイルのSHA-256 | 64文字の16進数 |
| `builtAt` | ビルドした時刻（UTC、ISO 8601） | `2027-01-21T11:00:32Z` |

Botは `sourceFile` と `sourceSha256` を見て、自分が置いた画像が公開されたかを確かめる。

### 5.5 URL

- URLはこれまでどおり `GITHUB_REPOSITORY` から作る。所有者名をコードに書かない
- ホスト名は小文字にする（例：`https://nomad-vrc.github.io/nomad-assets`）
- `PAGES_BASE_URL` での上書きは残す

### 5.6 エラーの出し方

- 問題が複数あれば、まとめて全部出す
- 「どのファイルが」「なぜだめか」「どう直すか」を日本語で書く
- 終了コードは1

例：

```text
エラー: flyers/2027-02-06.png は使えない名前です。YYYYMMDD.png に直してください（例: 20270206.png）
```

### 5.7 GitHub Actions

| きっかけ | 動き |
|---|---|
| `main` へのpush、手動実行 | テスト → ビルド → 公開 |
| プルリクエスト | テスト → ビルドまで。公開しない |

- テストかビルドが失敗したら、公開しない
- `main` での失敗は、Discordに通知する。送り先は secret `DISCORD_WEBHOOK_URL`。未登録なら通知を飛ばし、それを理由に失敗させない
- 通知には、失敗したこと、コミットしたファイル名、実行ログのURLを入れる
- プルリクエストの実行では、secretと公開用の権限を使わない
- `concurrency` は今の設定（途中で止めない）を保つ
- Pillowのバージョンを `requirements.txt` で固定する

### 5.8 README

GitHubに慣れていない人でも読める手順にする。

1. フライヤーを差し替える（ブラウザでの置き方）
2. 公開後に直す（`_v2` を足す）
3. 前の画像に戻す（足したファイルを消す）
4. 切り替わったか確かめる（`manifest.json` の `sourceFile` を見る。ワールドは入り直す）
5. 失敗したときの見方
6. 注意：このリポジトリは公開。**告知の前に画像を置くと、誰でも見られる**

### 5.9 片づけ

- `.gitignore` を足す（`.DS_Store`、`_site/`、`__pycache__/`、`.pytest_cache/`）
- コミット済みの `.DS_Store` を消す

## 6. Botとの約束

Botは別に作る。このリポジトリは、次の使い方で動くことを保証する。

1. X（Twitter）への投稿と同時に、Botが `flyers/YYYYMMDD.png` を `main` に直接コミットする。1回に1ファイル
2. 直すときは、同じ日付で版の番号を1つ上げて足す。上書きしない
3. Botは `/manifest.json` を定期的に読み、`sourceFile` と `sourceSha256` が一致したら成功とみなす
4. 10分たっても一致しなければ、BotがDiscordに知らせる。Xへの投稿は取り消さない
5. Botの権限は、このリポジトリの Contents の書き込みだけにする

`manifest.json` はキャッシュで古い内容が返ることがある。Botは `?t=<時刻>` を付けて読む。

## 7. 完了の条件

### テスト（pytest）

画像はテストの中で小さく作る。`flyers/` の実物を使わない。

- [ ] 日付が新しい画像が選ばれる
- [ ] 同じ日付なら `_v10` が `_v2` より優先される
- [ ] 存在しない日付、形式外の名前、180日より先の日付、壊れた画像で、終了コードが1になる
- [ ] 問題が2つあるとき、2つとも表示される
- [ ] `.DS_Store` があっても止まらない
- [ ] 透明部分のある画像が、RGBのPNGになる
- [ ] 3000×4000の画像が、1536×2048になる
- [ ] `manifest.json` に、今あるキーと新しいキーがそろっている
- [ ] `GITHUB_REPOSITORY=NOMAD-VRC/nomad-assets` で、URLのホスト名が小文字になる
- [ ] `flyers/` が空のとき、わかりやすいエラーが出る

### 実物での確認

- [ ] 今ある3枚でビルドが通り、`sourceFile` が `20260830.png` になる
- [ ] 3章の公開パスがすべて `_site/` にある

### 進め方

- 作業用ブランチで直し、プルリクエストを作る。`main` に直接pushしない（pushすると公開される）
- 仕様に迷ったら、3章を優先する。それでも決まらなければ質問する

## 8. 人がやること（Claude Codeはやらない）

**Season 1のワールドを公開する前に済ませる。** 移すと画像のURLが変わり、古いURLからの転送はない。
参考：https://docs.github.com/en/repositories/creating-and-managing-repositories/transferring-a-repository

1. 改修のプルリクエストを確認して、マージする
2. リポジトリを `NOMAD-VRC` へ移す（Settings → Danger Zone → Transfer）
3. 移した先で Settings → Pages を開き、Source が「GitHub Actions」か確かめる
4. Discordのウェブフックを作り、secret `DISCORD_WEBHOOK_URL` に登録する
5. Actionsを手動で実行し、`https://nomad-vrc.github.io/nomad-assets/flyers/latest.png` が開けるか確かめる
6. 古いURLを使っているワールドを調べ、新しいURLに変えて上げ直す
7. 管理できる人を2人以上にする
