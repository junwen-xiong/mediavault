# third_party — 第三方库源码

这里放**只读参考用**的第三方项目源码，**不纳入主仓库版本控制**（见根目录 `.gitignore`），也不参与构建。

## 目录

| 目录 | 项目 | 版本 | 用途 |
|---|---|---|---|
| `element-plus/` | [element-plus/element-plus](https://github.com/element-plus/element-plus) | `2.14.9` | 网页端 UI 组件库源码；查组件实现、CSS 变量、暗色主题细节 |

## 为什么单独放这里

- 查 Element Plus 的组件真实实现（比如 `el-select` 的 popper 结构、`theme-chalk` 的变量名）比翻文档快
- 需要深度定制某个组件时，可以直接对着源码改我们的覆盖规则
- 不污染 `web/node_modules/`（那是 npm 管理的，升级即覆盖）
- 不进 git：2700+ 文件、10MB，进仓库会永久拖大 git 历史

## 运行时用的不是这份

`web/` 构建时解析的是 `web/node_modules/element-plus`（`web/package.json` 的依赖）。
这份源码**只做阅读参考**，两者版本号保持一致（`2.14.9`）。

## 更新方式

```powershell
# 1. 看 web/package.json 里锁定的 element-plus 版本
# 2. 下载对应 tag 的源码包（tag 不带 v 前缀）
$tag = "2.14.9"
node -e "const fs=require('fs');fetch('https://codeload.github.com/element-plus/element-plus/tar.gz/refs/tags/$tag').then(async r=>{if(!r.ok)throw new Error('HTTP '+r.status);const b=Buffer.from(await r.arrayBuffer());fs.writeFileSync('third_party/ep.tar.gz',b)}).catch(e=>{console.error(e.message);process.exit(1)})"

# 3. 解压替换
cd third_party
tar -xzf ep.tar.gz
Remove-Item -Recurse -Force element-plus
Rename-Item "element-plus-$tag" element-plus
Remove-Item ep.tar.gz
```

## 许可证

各目录保留原项目 LICENSE，遵循其许可证使用：

| 项目 | 许可证 |
|---|---|
| element-plus | MIT（见 `element-plus/LICENSE`） |
