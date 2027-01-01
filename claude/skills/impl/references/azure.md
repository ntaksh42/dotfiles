# Azure DevOps での操作

Azure DevOps Services（`dev.azure.com` と `visualstudio.com`）で使える。オンプレミスの Azure DevOps Server には対応していない。

PR の操作は `azure-pr.mjs` で行う。`az repos pr` には画像を添付するコマンドがなく、Windows では複数行の本文を渡すと崩れる。認証には `az login` の結果か、環境変数 `AZURE_DEVOPS_EXT_PAT` を使う。`sign-in failed` と出たら、ログインをユーザーに頼む。

このスクリプトは Azure の実リポジトリで通しの確認をしていない。初めて使うときは、出力と PR の画面を 1 段階ずつ確かめる。

## 要件を読む

```bash
node "<skill dir>/scripts/azure-pr.mjs" work-item <ID>
node "<skill dir>/scripts/azure-pr.mjs" find
```

`find` は、今のブランチから出ている PR を探す。ユーザーが指定した Work Item の本文と受け入れ条件は、要件として扱う。コメントは参考情報とし、作るものを変える内容があればユーザーに確認する。

## 既にある PR

```bash
node "<skill dir>/scripts/azure-pr.mjs" show <番号>
```

## PR を作る・直す

```bash
git push -u origin HEAD
node "<skill dir>/scripts/azure-pr.mjs" create --title "<タイトル>" --body-file <本文> --image <図>.png --work-items <ID>
node "<skill dir>/scripts/azure-pr.mjs" update <番号> --body-file <本文> --image <図>.png
```

- 図は、`check-svg.mjs` が出力した PNG を渡し、本文でも `./<図>.png` と書く。公式の資料が挙げる添付の形式に SVG は無い。
- 本文は画像の URL を含めて 4000 字までにする。
- 対応する Work Item が無ければ `--work-items` を省く。本文に `Closes` は書かない。
- 図を変えないなら、今の本文にある画像の URL を残し、`--image` を付けない。
- 終了コード 1 は、PR は作られたが画像を付けられなかったことを示す。作り直さずに `update` で付け直す。

作った後に `show` を実行し、画像の参照が `https://dev.azure.com/` で始まる URL になっているかを確かめる。

## 自動マージ

`gate.autoMerge` が `true` のときだけ実行する。対象のパスを絞ったビルドは、変更したファイルによっては実行されないので、必須チェックに数えていない。

```bash
node "<skill dir>/scripts/azure-pr.mjs" auto-complete <番号> --strategy <noFastForward|squash|rebase|rebaseMerge>
az repos pr update --id <番号> --auto-complete false   # 解除
```

マージの方法はメモに従う。ポリシーで方法が制限されていることがあるので、最近の PR と同じ方法を選ぶ。`az repos pr update --bypass-policy` は使わない。

## CI のログと再実行

`wait-pr.mjs` は、分かる場合に `build <ID>` を出す。出ないときは `az pipelines runs list --branch refs/pull/<番号>/merge` で探す。

```bash
az devops invoke --area build --resource timeline --route-parameters project="<プロジェクト>" buildId=<ID> --query "records[?result=='failed'].{name:name,log:log.id}"
az devops invoke --area build --resource logs --route-parameters project="<プロジェクト>" buildId=<ID> logId=<ログの ID>
```

再実行は、PR の画面にあるチェックの「Re-queue」と同じ操作を次のコマンドで行う。

```bash
az repos pr policy list --id <番号> --query "[].{id:evaluationId,name:configuration.settings.displayName,status:status}"
az repos pr policy queue --id <番号> --evaluation-id <評価の ID>
```
