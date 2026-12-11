# third_party — 已迁出到共享目录

第三方库源码**不再放这里**：已统一迁到 `D:\code\_shared`，供 `D:\code` 下多个工程共用。

| 路径 | 说明 |
|---|---|
| `D:\code\_shared\vendor\element-plus\` | Element Plus `2.14.9` 源码（只读参考 / 版本基准） |
| `D:\code\_shared\ui-foundation\` | UI 基座（Element 暗色 token 映射等），本工程用 alias `@ui` 引用 |
| `D:\code\MediaVault\third_party\element-plus` | **junction**（`mklink /J`）指向 `_shared/vendor/element-plus`，只为保持工程内相对路径可用 |

约定、消费方式、新工程接入清单见 [`D:\code\_shared\README.md`](../../_shared/README.md)。

## 运行时用的不是这份源码

`web/` 构建解析的是 `web/node_modules/element-plus`（npm 依赖），源码目录只做阅读参考，两者版本保持一致（`2.14.9`）。

## 更新方式

```powershell
$tag = "2.14.9"   # 与 web/package.json 保持一致
cd D:\code\_shared\vendor
node -e "const fs=require('fs');fetch('https://codeload.github.com/element-plus/element-plus/tar.gz/refs/tags/$tag').then(async r=>{if(!r.ok)throw new Error('HTTP '+r.status);const b=Buffer.from(await r.arrayBuffer());fs.writeFileSync('ep.tar.gz',b)}).catch(e=>{console.error(e.message);process.exit(1)})"
tar -xzf ep.tar.gz
Remove-Item -Recurse -Force element-plus
Rename-Item "element-plus-$tag" element-plus
Remove-Item ep.tar.gz
```

## 许可证

| 项目 | 许可证 |
|---|---|
| element-plus | MIT（见 `_shared/vendor/element-plus/LICENSE`） |
