"""D-03 通知（需求 D-03-01～D-03-05），归 M3-B 维护。

- router.py：内部接收接口（服务令牌）与站内信接口（用户令牌）
- store.py：通知存储、同一事件去重、收件人校验、站内信查询与已读
- catalog.py：允许发送的通知类别
邮件投递在 services/d/worker.py（d-worker 进程）。
"""
