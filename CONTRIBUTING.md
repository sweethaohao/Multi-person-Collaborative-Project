# 从 Issue 到合并

采用同仓库短分支。组长首次发布基础框架后，每个人（包括组长）用自己的账号提交。请先确认已接受协作邀请，检查 git config user.name 和 git config user.email，使用本人在 GitHub 验证过的邮箱或隐私邮箱。

## 领取任务

组长照 [任务清单](docs/tasks.md) 建五个 Issue，选 Assignee，写明交付日、验收例子和审查人。依赖未解决就在对应 Issue 留言。群聊用于提醒，接口决策写回仓库。不要公开个人联系方式、学号和真实成绩。

首次加入的同学在自己的工作目录执行，已有仓库的组长跳过这一步。

```powershell
git clone https://github.com/sweethaohao/Multi-person-Collaborative-Project.git
cd Multi-person-Collaborative-Project
```

## 示例流程

假设 A1 领到 Issue 12。替换编号和模块名，按 README 安装依赖。

```powershell
git switch main
git pull --ff-only origin main
git switch -c feat/12-understand
# 实现代码和测试后
.\.venv\Scripts\python -m unittest discover -s tests -v
git status --short
git add assistant/understand tests/test_understand.py
git diff --cached
git commit -m "feat(understand): 识别混合提问并保留两个检索目标"
git push -u origin feat/12-understand
```

在 GitHub 创建指向 main 的 PR，正文写 Closes #12，附验证结果。审查人拉取分支运行测试，检查一条失败路径，留下具体意见。作者在原分支继续提交并推送，解决讨论后由组长或指定审查人合并。建议至少一人批准且 CI 通过，保留各成员提交记录。组长的 PR 交组员审查。

若主线更新，在自己的功能分支依次执行 `git fetch origin` 和 `git merge origin/main`。遇到冲突先与相关作者核对，再编辑冲突文件，逐个 git add，重跑测试并 git commit、git push。需要撤销本次未完成的合并可用 git merge --abort。不要强推共享分支。

合并后切回 main 并 git pull --ff-only，再从最新 main 开下一条分支。提交报告时每人保留 Issue、PR、审查记录和测试样例链接。
