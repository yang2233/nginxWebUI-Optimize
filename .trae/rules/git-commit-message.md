---
alwaysApply: false
description: 
scene: git_message
---
请按以下格式生成中文提交说明：

第一行：[提交类型]：<一句话概括本次变更的核心内容>

后续详细说明（每行一条，用 "- " 开头，控制在1~3条）：
- <变更点1>
- <变更点2>
- <变更点3>

提交类型可选值：feat / fix / docs / style / refactor / perf / test / chore / add / remove / update

示例输出：

feat：新增用户个人资料编辑功能

- 支持修改昵称、头像和个性签名
- 增加头像上传前的裁剪预览能力
- 编辑表单增加必填校验与字符长度限制
