"""Render GearFlow's key mechanism overview from one editable scene."""

from render_logical_architecture import (
    ACCENT, AI_FILL, AI_INK, INK, LINE, MUTED, PALE, SOFT, WHITE, write_outputs,
)


def make_scene():
    boxes, labels, edges = [], [], []

    def label(key, x, y, value, size=20, bold=False, color=INK, align="left"):
        labels.append(dict(id=key, x=x, y=y, value=value, size=size,
                           bold=bold, color=color, align=align))

    def box(key, x, y, width, height, title, *, fill=WHITE, stroke=ACCENT,
            title_size=21):
        boxes.append(dict(id=key, x=x, y=y, width=width, height=height,
                          fill=fill, stroke=stroke, dashed=False, container=False))
        label(key + "-title", x + width / 2, y + height / 2, title,
              title_size, True, stroke, "center")

    def panel(key, x, y, width, height, title, stroke=ACCENT):
        boxes.append(dict(id=key, x=x, y=y, width=width, height=height,
                          fill=PALE, stroke=stroke, dashed=False, container=True))
        label(key + "-heading", x + 24, y + 37, title, 24, True, stroke)

    def edge(key, points, *, color=LINE):
        edges.append(dict(id=key, source=None, target=None, points=points,
                          dashed=False, arrow=True, color=color))

    label("title", 600, 48, "GearFlow 关键机制全景", 31, True, INK, "center")
    label("subtitle", 600, 84,
          "从业务事实到一致性控制，再到可追溯结果", 20, False, MUTED, "center")

    panel("assets", 35, 125, 550, 340, "01 资产身份与实物状态", ACCENT)
    box("spu", 65, 205, 150, 66, "类型 SPU", fill=SOFT, title_size=19)
    box("sku", 245, 205, 150, 66, "实例 SKU", fill=SOFT, title_size=19)
    box("physical", 425, 205, 130, 66, "物理状态", fill=SOFT)
    edge("spu-to-sku", [(215, 238), (245, 238)])
    edge("sku-to-state", [(395, 238), (425, 238)])
    label("asset-state-flow", 65, 319,
          "常规流转：可使用 → 使用中 → 待验收", 19)
    label("asset-inspection", 65, 355,
          "验收后：可使用 / 待维修；淘汰另行确认", 19)
    label("asset-separation", 65, 391,
          "未来预约不自动改变设备物理状态", 19)
    label("asset-source", 65, 432, "依据：SRS 两级台账与双状态模型", 19, color=MUTED)

    panel("schedule", 615, 125, 550, 340, "02 闭区间档期与实例互斥", "#2F7D74")
    box("window", 645, 205, 150, 66, "闭区间", fill="#EDF6F4", stroke="#2F7D74")
    box("instance-lock", 820, 205, 130, 66, "实例行锁", fill="#EDF6F4", stroke="#2F7D74")
    box("locked-recheck", 975, 205, 155, 66, "锁内重新校验", fill="#EDF6F4", stroke="#2F7D74", title_size=19)
    edge("window-to-lock", [(795, 238), (820, 238)], color="#2F7D74")
    edge("lock-to-recheck", [(950, 238), (975, 238)], color="#2F7D74")
    label("schedule-checks", 645, 319,
          "锁内复查：物理可用、预约与本单重叠", 19)
    label("schedule-result", 645, 355,
          "申请、明细、预约与审计一起提交", 19)
    label("schedule-rollback", 645, 391,
          "任一失败：整体回滚；同日保护仍生效", 19)
    label("schedule-source", 645, 432, "依据：§4.5.1–§4.5.2；具体实现待验证", 19, color=MUTED)

    panel("request", 35, 500, 550, 340, "03 双版本修订与整单事务", "#8A6840")
    box("req-id", 65, 580, 145, 66, "REQ 编号", fill="#FBF5EC", stroke="#8A6840", title_size=19)
    box("revision", 235, 580, 135, 66, "双版本", fill="#FBF5EC", stroke="#8A6840")
    box("whole-transaction", 395, 580, 155, 66, "整单事务", fill="#FBF5EC", stroke="#8A6840", title_size=19)
    edge("req-to-revision", [(210, 613), (235, 613)], color="#8A6840")
    edge("revision-to-whole", [(370, 613), (395, 613)], color="#8A6840")
    label("revision-invalidation", 65, 687,
          "申请与明细分层修订；旧核查及确认失效", 19)
    label("resubmit", 65, 723,
          "驳回后同 REQ 重提，明细回到待核查", 19)
    label("single-pending", 65, 759,
          "同项目最多一张待审批；成功才整单生效", 19)
    label("request-source", 65, 807, "依据：已裁决业务规则；技术方案待验证", 19, color=MUTED)

    panel("evidence", 615, 500, 550, 340, "04 私有物证与追加式审计", AI_INK)
    box("temp-file", 645, 580, 145, 66, "私有暂存区", fill=AI_FILL, stroke=AI_INK, title_size=19)
    box("bound-file", 815, 580, 145, 66, "已绑定物证", fill=AI_FILL, stroke=AI_INK)
    box("audit", 985, 580, 145, 66, "审计事件", fill=AI_FILL, stroke=AI_INK)
    edge("temp-to-bound", [(790, 613), (815, 613)], color=AI_INK)
    edge("bound-to-audit", [(960, 613), (985, 613)], color=AI_INK)
    label("evidence-lifecycle", 645, 687,
          "未绑定满 24 h 可清理；已绑定物证不自动回收", 19)
    label("audit-target", 645, 723,
          "审计用目标类型与编号定位；更正引用前序", 19)
    label("audit-retention", 645, 759,
          "弃用编号及历史永久保留，其余期限待定", 19)
    label("audit-limit", 645, 807,
          "应用层追加约束；不保证抵御高权限篡改", 19, color=MUTED)

    label("footer", 600, 910,
          "图示为架构方案，待实现验证；流程扩展按团队裁决执行。",
          19, False, MUTED, "center")
    return boxes, labels, edges


def main():
    write_outputs(
        "key-mechanisms", *make_scene(),
        title="图 4-2 GearFlow 关键机制全景",
        description=("GearFlow 四条关键机制：SPU/SKU 两级资产与独立物理状态；自然日闭区间、"
                    "设备实例行锁和锁内重新校验；原 REQ 双版本修订与整单事务；私有物证生命周期及追加式审计。"
                    "未裁决扩展不构成现行需求。"),
    )


if __name__ == "__main__":
    main()
