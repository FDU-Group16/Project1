# 需求追踪矩阵

> 由 `scripts/trace.py` 从需求、测试和提交记录生成。“已验证”表示找到了测试引用，是否通过请查实际运行记录。仅匹配到提交的标为“已实现”，其余按 `deferred.yml` 区分“已延期”和“未开始”。

| 需求 | 优先级 | 状态 | 测试 | 首次提交 | 备注 |
| --- | --- | --- | --- | --- | --- |
| D-01-01 登录 | P0 | 已验证 | `services/d/tests/test_identity_auth.py:test_D_01_01_AC1_AC5_login_context_session_and_storage`<br>`services/d/tests/test_identity_auth.py:test_D_01_01_AC2_AC4_identical_public_failures`<br>`services/d/tests/test_identity_auth.py:test_D_01_01_AC3_AC7_failures_lock_from_fifth_and_unknowns_count`<br>等共 8 项 | `368c680` | — |
| D-01-02 令牌校验与当前身份 | P0 | 已验证 | `services/d/tests/test_identity_auth.py:test_D_01_02_AC1_AC2_D_01_03_AC1_session_expiry_and_revocation`<br>`services/d/tests/test_identity_admin.py:test_D_01_02_AC4_D_01_06_AC3_AC4_AC5_role_edit_effects_and_invariants`<br>`services/d/tests/test_identity_auth.py:test_D_01_02_AC4_effective_permissions_on_next_request` | `ad0bdfe` | — |
| D-01-03 退出 | P0 | 已验证 | `services/d/tests/test_identity_auth.py:test_D_01_02_AC1_AC2_D_01_03_AC1_session_expiry_and_revocation` | `2e9468e` | — |
| D-01-04 用户管理 | P0 | 已验证 | `services/d/tests/test_identity_admin.py:test_D_01_04_AC1_create_login_filter_and_edit`<br>`services/d/tests/test_identity_admin.py:test_D_01_04_AC2_duplicate_and_disabled_username`<br>`services/d/tests/test_identity_admin.py:test_D_01_04_AC3_AC4_protect_admin_and_rollback`<br>等共 7 项 | `368c680` | — |
| D-01-05 修改本人密码 | P1 | 已延期 | — | — | 12/11 冲刺范围外（有时间就做项），期末前完成 |
| D-01-06 角色与权限管理 | P0 | 已验证 | `services/d/tests/test_identity_admin.py:test_D_01_02_AC4_D_01_06_AC3_AC4_AC5_role_edit_effects_and_invariants`<br>`services/d/tests/test_identity_admin.py:test_D_01_04_AC7_D_01_06_R6_admin_changes_have_one_redacted_event_each`<br>`services/d/tests/test_identity_admin.py:test_D_01_06_R6_role_creation_rolls_back_when_audit_write_fails` | `087cb1a` | — |
| D-01-07 院系管理 | P1 | 已延期 | — | — | 12/11 冲刺范围外（有时间就做项），期末前完成 |
| D-01-08 用户目录（内部） | P0 | 已验证 | `services/d/tests/test_identity_auth.py:test_D_01_08_AC1_AC2_AC3_D_01_09_AC1_AC2_directory_scope` | — | — |
| D-01-09 服务间认证 | P0 | 已验证 | `services/d/tests/test_identity_auth.py:test_D_01_08_AC1_AC2_AC3_D_01_09_AC1_AC2_directory_scope` | `3c69960` | — |
| D-01-10 初始化与种子 | P0 | 已验证 | `services/d/tests/test_identity_seed.py:test_D_01_10_AC1_demo_catalog_and_admin_edits_survive_repeated_seeding`<br>`services/d/tests/test_identity_seed.py:test_D_01_10_AC1_generated_demo_password_private_and_stable`<br>`services/d/tests/test_test_accounts.py:test_D_01_10_AC1_first_run_rollback_reuses_private_demo_password`<br>等共 4 项 | `087cb1a` | — |
| D-02-01 房间登记 | P0 | 已验证 | `services/d/tests/test_master_data.py:test_D_02_01_AC1_code_is_unique_even_after_retirement`<br>`services/d/tests/test_master_data.py:test_D_02_01_AC2_invalid_open_hours`<br>`services/d/tests/test_master_data.py:test_D_02_01_AC3_without_manage_permission_cannot_create`<br>等共 4 项 | `96bd0fb` | — |
| D-02-02 房间维护 | P0 | 已验证 | `services/d/tests/test_master_data.py:test_D_02_02_R5_audit_mutations_and_rollback` | `faeb2b8` | — |
| D-02-03 座位登记 | P0 | 已实现 | — | `ad0d520` | — |
| D-02-04 座位维护 | P0 | 已实现 | — | `ad0d520` | — |
| D-02-05 查询与可见范围 | P0 | 已验证 | `services/d/tests/test_master_data.py:test_D_02_05_AC1_department_filter`<br>`services/d/tests/test_master_data.py:test_D_02_05_AC2_direct_lookup_blocks_other_departments`<br>`services/d/tests/test_master_data.py:test_D_02_05_AC3_teacher_room_scope_and_query_filters` | `96bd0fb` | — |
| D-02-06 内部查询接口 | P0 | 已验证 | `services/d/tests/test_master_data.py:test_D_02_06_three_callers_use_their_own_tokens` | `96bd0fb` | — |
| D-03-01 接收通知请求 | P0 | 已验证 | `services/d/tests/test_notifications.py:test_D_03_01_AC1_same_event_three_times_one_notification_one_email`<br>`services/d/tests/test_notifications.py:test_D_03_01_AC1_D_03_03_AC1_AC2_mailpit_delivery_and_recovery`<br>`services/d/tests/test_notifications.py:test_D_03_01_AC2_same_event_different_content_is_409`<br>等共 7 项 | `9984f0a` | — |
| D-03-02 站内信 | P0 | 已验证 | `services/d/tests/test_notifications.py:test_D_03_02_AC1_inbox_is_private`<br>`services/d/tests/test_notifications.py:test_D_03_02_AC2_mark_read_and_read_all_clear_unread_count`<br>`services/d/tests/test_notifications.py:test_D_03_01_source_system_must_match_service_token`<br>等共 4 项 | `9984f0a` | — |
| D-03-03 邮件渠道 | P0 | 已验证 | `services/d/tests/test_notifications.py:test_D_03_01_AC1_D_03_03_AC1_AC2_mailpit_delivery_and_recovery`<br>`services/d/tests/test_notifications.py:test_D_03_03_AC1_email_has_recipient_subject_and_body`<br>`services/d/tests/test_notifications.py:test_D_03_03_AC2_smtp_down_keeps_pending_then_delivers_after_backoff`<br>等共 7 项 | `9984f0a` | — |
| D-03-04 通知投递管理 | P1 | 已延期 | — | — | 12/11 冲刺范围外（P1），期末前完成 |
| D-03-05 通知目录 | P0 | 已验证 | `services/m3/tests/test_d_events.py:test_D_04_02_M3_lifecycle_records_actions_and_D_03_05_recipients`<br>`services/m3/tests/test_d_events.py:test_M3_09_D_03_05_dispatch_fanout_and_stable_retry_receipts`<br>`services/m3/tests/test_d_events.py:test_D_03_05_concurrent_directory_claim_and_expired_lease_expand_once` | `9984f0a` | — |
| D-03-06 用户通知偏好 | P2 | 已延期 | — | — | 12/11 冲刺范围外（P2），期末前完成 |
| D-04-01 审计写入 | P0 | 已验证 | `services/d/tests/test_audit.py:test_D_04_01_validate_actor_type_result_and_4kb_limit`<br>`services/d/tests/test_audit.py:test_D_04_01_source_system_must_match_service_token`<br>`services/d/tests/test_audit.py:test_D_04_01_internal_requires_valid_service_token`<br>等共 7 项 | `a2e8ff1` | — |
| D-04-02 必须审计的动作清单 | P0 | 已验证 | `services/m3/tests/test_d_events.py:test_D_04_02_M3_lifecycle_records_actions_and_D_03_05_recipients` | `59cbd4b` | — |
| D-04-03 审计查询 | P0 | 已验证 | `services/d/tests/test_audit.py:test_D_04_03_AC2_forbidden_without_audit_read`<br>`services/d/tests/test_audit.py:test_D_04_03_AC3_put_and_delete_return_405`<br>`services/d/tests/test_audit.py:test_D_04_03_AC4_idempotent_event_id_single_row`<br>等共 4 项 | `a2e8ff1` | — |
| D-04-04 保留与清理 | P1 | 已延期 | — | — | 12/11 冲刺范围外（P1），期末前完成 |
| D-04-05 导出 | P2 | 已延期 | — | — | 12/11 冲刺范围外（P2），期末前完成 |
| D-05 统一配置 | P0 | 已延期 | — | — | 12/11 冲刺范围外（有时间就做项），期末前完成 |
| E-01 项目规则机器可读并随代码版本管理 | P0 | 已实现 | — | `93951ec` | — |
| E-02 分支与合并策略 | P0 | 已实现 | — | `92b5a74` | — |
| E-03 提交与 PR 质量 | P0 | 已实现 | — | `92b5a74` | — |
| E-04 持续集成 | P0 | 已实现 | — | `92b5a74` | — |
| E-05 测试环境自动部署 | P0 | 已实现 | — | `b6d2734` | — |
| E-06 生产环境发布与回退 | P0 | 已实现 | — | `9f90402` | — |
| E-07 数据库演进 | P0 | 已实现 | — | `c44885f` | — |
| E-08 部署窗口与锁 | P0 | 已实现 | — | `3d06ed4` | — |
| E-09 测试有效性 | P0 | 已实现 | — | `2a2312d` | — |
| E-10 需求追踪 | P0 | 已实现 | — | `ada30ed` | — |
| E-11 基础设施脚本化 | P0 | 已实现 | — | `874fe2f` | — |
| E-12 工程伦理融入过程 | P0 | 未开始 | — | — | — |
| E-13 AI 协作流程 | P0 | 已实现 | — | `98102ad` | — |
| E-14 文档瘦身与临时机制清理 | P1 | 未开始 | — | — | — |
| AG-01 插件形态 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| AG-02 身份 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| AG-03 覆盖范围 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| AG-04 真实调用 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| AG-05 追问 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| AG-06 写操作确认 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| AG-07 错误转述 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| AG-08 可追溯 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| AG-09 测试 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |
| M1-01 可见范围与访问控制 | P0 | 已验证 | `services/m1/tests/test_behavior.py:test_m101_department_filter_and_direct_booking_denial` | `faeb2b8` | — |
| M1-02 座位搜索 | P0 | 已验证 | `services/m1/tests/test_search_completion.py:test_M1_02_AC1_other_student_never_gets_conflict_details_and_can_book_adjacent`<br>`services/m1/tests/test_behavior.py:test_M1_02_AC2_socket_contract_and_legacy_filter`<br>`services/m1/tests/test_search_completion.py:test_M1_02_AC2_building_room_socket_and_natural_order`<br>等共 9 项 | `faeb2b8` | — |
| M1-03 创建预约 | P0 | 已验证 | `services/m1/tests/quota_mutation.py`<br>`services/m1/tests/test_behavior.py:test_M1_03_AC5_upcoming_quota_and_cancel` | `faeb2b8` | — |
| M1-04 取消预约 | P0 | 已验证 | `services/m1/tests/test_behavior.py:test_m103_half_open_boundary_and_cancel` | — | — |
| M1-05 我的预约与详情 | P0 | 已验证 | `services/m1/tests/test_behavior.py:test_m106_history_is_private_and_rebook_checks_current_rules`<br>`services/m1/tests/test_behavior.py:test_M1_06_AC1_M1_05_AC2_rebook_preserves_original_and_current` | — | — |
| M1-06 再次预约（历史复用） | P0 | 已验证 | `services/m1/tests/test_behavior.py:test_M1_06_AC1_M1_05_AC2_rebook_preserves_original_and_current`<br>`services/m1/tests/test_behavior.py:test_m106_history_is_private_and_rebook_checks_current_rules` | — | — |
| M1-07 签到屏与每日签到码 | P0 | 已验证 | `apps/web/src/modules/m1/tests/attendance.browser.cjs`<br>`services/m1/tests/test_behavior.py:test_M1_07_AC1_AC2_AC3_midnight_permissions_and_privacy` | `8135d0a` | — |
| M1-08 学生签到 | P0 | 已验证 | `apps/web/src/modules/m1/tests/attendance.browser.cjs`<br>`services/m1/tests/test_behavior.py:test_M1_08_AC1_AC2_AC3_owner_room_day_and_time_window`<br>`services/m1/tests/test_behavior.py:test_M1_08_AC2_AC6_scan_owner_room_window_and_concurrency`<br>等共 5 项 | `b6d2734` | — |
| M1-09 提醒与违约调度 | P0 | 已验证 | `services/m1/tests/test_behavior.py:test_m105_exact_deadlines_restart_and_breach_idempotency`<br>`services/m1/tests/test_behavior.py:test_m105_downtime_skips_obsolete_reminders`<br>`services/m1/tests/test_fairness.py:test_M1_10_AC3_M1_09_AC5_concurrent_catchup_warns_on_third_only`<br>等共 4 项 | `b6d2734` | — |
| M1-10 违约记录 | P0 | 已验证 | `services/m1/tests/test_fairness.py:test_M1_10_AC1_M1_10_AC2_personal_snapshot_summary_and_window_boundary`<br>`apps/web/src/modules/m1/tests/attendance.browser.cjs`<br>`services/m1/tests/test_fairness.py:test_M1_10_AC3_M1_09_AC5_concurrent_catchup_warns_on_third_only`<br>等共 4 项 | `8135d0a` | — |
| M1-11 运营统计 | P0 | 已验证 | `services/m1/tests/test_behavior.py:test_m107_statistics_facts_and_permissions` | — | — |
| M1-12 预约参数配置 | P0 | 已验证 | `services/m1/tests/test_behavior.py:test_M1_12_settings_permissions_limits_and_horizon` | `faeb2b8` | — |
| M1-13 座位状态与来源追溯（M2/M3 写回提供方） | P0 | 已验证 | `services/m1/tests/test_behavior.py:test_m108_revision_tombstone_union_and_payload_identity`<br>`services/m1/tests/test_behavior.py:test_m108_m2_conflict_m3_retains_booking_and_provenance` | — | — |
| M1-14 维修与停用期间的公平性 | P1 | 已验证 | `apps/web/src/modules/m1/tests/attendance.browser.cjs`<br>`services/m1/tests/test_fairness.py:test_M1_14_AC1_multiple_orders_released_before_polling_preserve_waiver`<br>`services/m1/tests/test_fairness.py:test_M1_14_AC1_half_open_ended_released_and_late_orders_do_not_waive`<br>等共 4 项 | `8135d0a` | R1 和 R2 在本地验证，R3 依赖 X-08 停用联动，仍待集成 |
| M1-15 提前签退 | P2 | 已延期 | — | — | 12/11 冲刺范围外（P2），期末前完成 |
| M2-01 申请资格（权限门槛） | P0 | 已验证 | `services/m2/tests/test_applicant_api.py:test_M2_01_AC1_AC2_AC3_AC5_eligibility`<br>`services/m2/tests/test_applicant_api.py:test_M2_01_AC1_identity_dependency_fails_closed`<br>`services/m2/tests/test_applicant_api.py:test_M2_01_AC4_pending_limit` | — | — |
| M2-02 查看可申请教室与空闲情况 | P0 | 已验证 | `services/m2/tests/test_applicant_api.py:test_M2_02_AC1_opening_filters_use_shanghai_local_day` | `8b352ae` | — |
| M2-03 提交申请（含 M1 预占） | P0 | 已验证 | `services/m2/tests/test_applicant_api.py:test_M2_03_AC2_AC7_AC8_input_time_and_idempotency`<br>`services/m2/tests/test_applicant_api.py:test_M2_03_AC3_revision_conflict_is_upstream_rejection`<br>`services/m2/tests/test_applicant_api.py:test_M2_03_AC3_conflict_and_permanent_rejection`<br>等共 7 项 | `c44885f` | — |
| M2-04 一级审批（院系） | P0 | 已验证 | `services/m2/tests/test_approvals.py:test_M2_04_AC1_M2_05_AC1_AC3_M2_10_AC1_AC2_AC3_two_level_approval_flow`<br>`services/m2/tests/test_approvals.py:test_M2_04_AC2_cross_department_forbidden_unit`<br>`services/m2/tests/test_approvals.py:test_M2_04_AC2_AC3_permission_and_self_approval_forbidden`<br>等共 7 项 | `0b87313` | — |
| M2-05 二级审批（场地） | P0 | 已验证 | `services/m2/tests/test_approvals.py:test_M2_04_AC1_M2_05_AC1_AC3_M2_10_AC1_AC2_AC3_two_level_approval_flow`<br>`services/m2/tests/test_approvals.py:test_M2_04_AC5_M2_05_AC2_reject_enqueues_m1_release` | `0b87313` | — |
| M2-06 撤回申请 | P0 | 已验证 | `services/m2/tests/test_applicant_api.py:test_M2_06_AC1_AC2_AC3_M2_09_owner_and_optimistic_version`<br>`services/m2/tests/test_approvals.py:test_M2_06_R3_withdraw_racing_approval`<br>`services/m2/tests/test_approvals.py:test_M2_06_R3_withdraw_racing_expiry` | `e46c450` | — |
| M2-07 取消已批准申请 | P1 | 已延期 | — | — | 12/11 冲刺范围外（总控 §1 今天不做），期末前完成 |
| M2-08 超时自动撤销 | P0 | 已验证 | `services/m2/tests/test_approvals.py:test_M2_08_AC1_AC3_AC4_AC5_expiration_boundary_and_concurrent_workers`<br>`tests/integration/recovery.py:test_IT_05`<br>`services/m2/tests/test_approvals.py:test_M2_08_AC2_deadline_formula_uses_start_minus_2h`<br>等共 4 项 | `c44885f` | — |
| M2-09 我的申请、详情与审批进度 | P0 | 已验证 | `services/m2/tests/test_applicant_api.py:test_M2_06_AC1_AC2_AC3_M2_09_owner_and_optimistic_version` | — | — |
| M2-10 审批待办与审批记录 | P0 | 已验证 | `services/m2/tests/test_approvals.py:test_M2_04_AC1_M2_05_AC1_AC3_M2_10_AC1_AC2_AC3_two_level_approval_flow` | `0b87313` | — |
| M2-11 M1 同步与失败处理 | P0 | 已验证 | `services/m2/tests/test_applicant_api.py:test_M2_11_AC1_AC2_release_retry_same_payload_and_notifications` | `c44885f` | — |
| M2-12 参数配置 | P1 | 已延期 | — | — | 12/11 冲刺范围外（总控 §1 今天不做），期末前完成 |
| M2-13 场地日历 | P2 | 已延期 | — | — | 12/11 冲刺范围外（总控 §1 今天不做，P2），期末前完成 |
| M3-01 故障上报 | P0 | 已验证 | `services/m3/tests/test_alignment_migration.py:test_M3_01_R4_existing_orders_and_pending_M1_survive_upgrade`<br>`services/m3/tests/test_api.py:test_M3_01_NETWORK_and_M3_10_AC3_search_by_display_number`<br>`services/m3/tests/test_http_directory.py:test_M3_01_R1_report_permission_is_required_even_for_a_valid_repair_identity`<br>等共 4 项 | `35270a2` | — |
| M3-02 派单与改派 | P0 | 未开始 | — | — | — |
| M3-03 开始维修（触发座位下架） | P0 | 未开始 | — | — | — |
| M3-04 完工 | P0 | 未开始 | — | — | — |
| M3-05 验收与返工 | P0 | 未开始 | — | — | — |
| M3-06 超时自动验收 | P1 | 已延期 | — | — | 12/11 冲刺范围外（有时间就做项），期末前完成 |
| M3-07 评价 | P0 | 未开始 | — | — | — |
| M3-08 取消与关闭无效工单 | P0 | 未开始 | — | — | — |
| M3-09 超时升级 | P0 | 已验证 | `services/m3/tests/test_d_events.py:test_M3_09_D_03_05_dispatch_fanout_and_stable_retry_receipts` | — | — |
| M3-10 工单列表与详情 | P0 | 已验证 | `services/m3/tests/test_api.py:test_M3_01_NETWORK_and_M3_10_AC3_search_by_display_number` | `35270a2` | — |
| M3-11 M1 同步与失败处理 | P0 | 已验证 | `services/m3/tests/test_d_events.py:test_M3_11_failed_sync_notifies_once_manual_retry_audited` | `35270a2` | — |
| M3-12 参数配置 | P1 | 已延期 | — | — | 12/11 冲刺范围外（P1），期末前完成 |
| M3-13 统计 | P2 | 已延期 | — | — | 12/11 冲刺范围外（P2），期末前完成 |
| X-01 M3 → M1 维修下架与恢复 | P0 | 已验证 | `tests/integration/repairs.py:test_IT_01`<br>`tests/integration/repairs.py:test_IT_02`<br>`tests/integration/repairs.py:test_IT_03` | `c07ba39` | — |
| X-02 M2 → M1 整室预占与释放 | P0 | 已验证 | `tests/integration/recovery.py:test_IT_05`<br>`tests/integration/recovery.py:test_IT_08`<br>`tests/integration/repairs.py:test_IT_03`<br>等共 6 项 | `c07ba39` | — |
| X-03 座位状态来源追溯 | P0 | 已验证 | `tests/integration/repairs.py:test_IT_01`<br>`tests/integration/repairs.py:test_IT_02`<br>`tests/integration/repairs.py:test_IT_03`<br>等共 5 项 | `c07ba39` | — |
| X-04 身份校验 | P0 | 已验证 | `tests/integration/identity.py:test_IT_10` | `c07ba39` | — |
| X-05 通知投递 | P0 | 已验证 | `tests/integration/recovery.py:test_IT_05`<br>`tests/integration/reminders.py:test_IT_11` | `c07ba39` | — |
| X-06 审计写入 | P0 | 已验证 | `tests/integration/identity.py:test_IT_12` | `c07ba39` | — |
| X-07 主数据查询 | P0 | 已验证 | `tests/integration/repairs.py:test_IT_01`<br>`tests/integration/rooms.py:test_IT_04`<br>`tests/integration/rooms.py:test_IT_07` | `c07ba39` | — |
| X-08 房间/座位停用 → M1 处理受影响预约 | P1 | 已延期 | — | — | 12/11 冲刺范围外（总控 §1 今天不做），期末前完成 |
| X-09 占用预查 | P1 | 已延期 | — | — | 12/11 冲刺范围外（总控 §1 今天不做），期末前完成 |
| X-10 自然语言代理 | 附加项 | 已延期 | — | — | 12/11 冲刺范围外（DP-16 附加项代理今天不做），阶段 4 完成 |

## 统计摘要

- 需求总数：102
- 已验证：54 · 已实现：14 · 已延期：26 · 未开始：8
- 未匹配到测试编号的 P0 验收标准：129 项

## 待核对测试引用的 P0 验收标准

- `D-01-01-AC5`
- `D-01-01-AC6`
- `D-01-02-AC2`
- `D-01-02-AC3`
- `D-01-02-AC5`
- `D-01-03-AC2`
- `D-01-03-AC3`
- `D-01-06-AC1`
- `D-01-06-AC2`
- `D-01-06-AC4`
- `D-01-06-AC5`
- `D-01-08-AC2`
- `D-01-08-AC3`
- `D-01-09-AC2`
- `D-01-09-AC3`
- `D-01-10-AC3`
- `D-02-01-AC4`
- `D-02-02-AC1`
- `D-02-02-AC2`
- `D-02-02-AC3`
- `D-02-02-AC4`
- `D-02-03-AC1`
- `D-02-03-AC2`
- `D-02-03-AC3`
- `D-02-03-AC4`
- `D-02-04-AC1`
- `D-02-04-AC2`
- `D-03-02-AC3`
- `D-04-03-AC1`
- `D-05-AC1`
- `D-05-AC2`
- `D-05-AC3`
- `D-05-AC4`
- `E-01-AC1`
- `E-01-AC2`
- `E-02-AC1`
- `E-02-AC2`
- `E-02-AC3`
- `E-03-AC1`
- `E-03-AC2`
- `E-04-AC1`
- `E-04-AC2`
- `E-05-AC1`
- `E-05-AC2`
- `E-05-AC3`
- `E-06-AC1`
- `E-06-AC2`
- `E-06-AC3`
- `E-07-AC1`
- `E-07-AC2`
- `E-07-AC3`
- `E-08-AC1`
- `E-08-AC2`
- `E-09-AC1`
- `E-09-AC2`
- `E-10-AC1`
- `E-10-AC2`
- `E-11-AC1`
- `E-13-AC1`
- `E-13-AC2`
- `M1-01-AC3`
- `M1-01-AC4`
- `M1-03-AC1`
- `M1-03-AC2`
- `M1-03-AC3`
- `M1-03-AC4`
- `M1-03-AC6`
- `M1-03-AC7`
- `M1-03-AC8`
- `M1-04-AC1`
- `M1-04-AC2`
- `M1-04-AC3`
- `M1-05-AC3`
- `M1-05-AC4`
- `M1-06-AC2`
- `M1-06-AC3`
- `M1-08-AC5`
- `M1-09-AC4`
- `M1-09-AC7`
- `M1-11-AC1`
- `M2-01-AC2`
- `M2-01-AC3`
- `M2-01-AC5`
- `M2-02-AC2`
- `M2-02-AC3`
- `M2-03-AC1`
- `M2-03-AC6`
- `M2-03-AC7`
- `M2-03-AC8`
- `M2-06-AC2`
- `M2-06-AC3`
- `M2-08-AC4`
- `M2-08-AC5`
- `M2-09-AC1`
- `M2-09-AC2`
- `M2-09-AC3`
- `M2-11-AC2`
- `M2-11-AC3`
- `M3-01-AC1`
- `M3-01-AC2`
- `M3-01-AC3`
- `M3-01-AC4`
- `M3-02-AC1`
- `M3-02-AC2`
- `M3-02-AC3`
- `M3-02-AC4`
- `M3-03-AC1`
- `M3-03-AC2`
- `M3-03-AC3`
- `M3-04-AC1`
- `M3-04-AC2`
- `M3-04-AC3`
- `M3-05-AC1`
- `M3-05-AC2`
- `M3-05-AC3`
- `M3-05-AC4`
- `M3-07-AC1`
- `M3-07-AC2`
- `M3-07-AC3`
- `M3-07-AC4`
- `M3-08-AC1`
- `M3-08-AC2`
- `M3-08-AC3`
- `M3-09-AC1`
- `M3-09-AC2`
- `M3-09-AC3`
- `M3-09-AC4`
- `M3-10-AC1`
- `M3-10-AC2`
