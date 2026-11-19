"""Render GearFlow's proposed deployment as matching publication assets.

Shares the logical figure's vector exporters, embedded CJK fonts, 180 mm
print width and 600 dpi raster settings. Run from a Python environment with
the dependencies documented in render_logical_architecture.py.
"""

from render_logical_architecture import (
    ACCENT, AI_FILL, AI_INK, INK, LINE, MUTED, PALE, SOFT, WHITE, write_outputs,
)


def make_deployment_scene():
    boxes, labels, edges = [], [], []

    def label(key, x, y, value, size=21, bold=False, color=INK, align="center"):
        labels.append(dict(id=key, x=x, y=y, value=value, size=size,
                           bold=bold, color=color, align=align))

    def box(key, x, y, width, height, title="", subtitle="", *, fill=WHITE,
            stroke=LINE, dashed=False, title_size=25, title_y=None,
            subtitle_y=None, container=False):
        boxes.append(dict(id=key, x=x, y=y, width=width, height=height,
                          fill=fill, stroke=stroke, dashed=dashed, container=container))
        if title:
            label(key+"-title", x+width/2, title_y or y+34,
                  title, title_size, True, stroke)
        if subtitle:
            label(key+"-subtitle", x+width/2, subtitle_y or y+71,
                  subtitle, color=MUTED)

    def edge(key, source, target, points, *, dashed=False, color=LINE):
        edges.append(dict(id=key, source=source, target=target, points=points,
                          dashed=dashed, arrow=True, color=color))

    box("host", 40, 220, 850, 690, fill=PALE, stroke=ACCENT, container=True)
    label("host-heading", 70, 251, "单台 Linux 主机", 25,
          True, ACCENT, "left")
    label("host-status", 860, 280, "Docker Compose · 拟采用", color=MUTED, align="right")

    box("browsers", 60, 30, 1080, 100, "桌面 / 手机浏览器",
        "同一响应式 Web 应用 · 同一 HTTPS 域名", stroke=ACCENT,
        title_size=27, title_y=63, subtitle_y=100)
    box("entry", 80, 310, 730, 100, "入口容器 · Caddy",
        "Vue 构建产物 · 静态资源 / API 反代", fill=SOFT,
        title_y=340, subtitle_y=376)
    box("app", 80, 490, 730, 120, "应用容器 · Spring Boot / Java",
        "业务模块 · 鉴权 · AI 网关 · 调用计量", fill=SOFT,
        title_y=521, subtitle_y=556)
    label("app-details", 445, 589, "服务端密钥 · 本地事务 · 外部调用分离")

    box("database", 80, 745, 310, 100, "数据库容器 · MySQL",
        "业务 · 预约 · 会话 · 审计", stroke=ACCENT)
    box("uploads", 500, 745, 310, 100, "私有图片持久卷",
        "暂存区 / 已绑定证据区", stroke=ACCENT)
    label("database-volume", 235, 872, "独立数据卷 · 持久化")
    label("uploads-temp-retention", 655, 872,
          "未绑定暂存 · 满 24 h 清理", 19, color=MUTED)
    label("uploads-bound-retention", 655, 898,
          "已绑定历史证据 · 不自动回收", 19, color=MUTED)

    box("external-ai", 930, 470, 240, 120, "外部 AI 服务",
        "建议接口 · 输入最小化", fill=AI_FILL, stroke=AI_INK, dashed=True)
    label("ai-sandbox-boundary", 1050, 575,
          "无业务状态写权限", 19, color=AI_INK)
    box("backup", 930, 780, 240, 125, "异机备份",
        "数据库 + 图片 + 清单", fill=PALE, stroke=ACCENT, dashed=True)

    edge("browser-to-entry", "browsers", "entry", [(445, 130), (445, 310)])
    label("https-ingress", 465, 174, "HTTPS 443 · 仅入口发布", align="left")
    edge("entry-to-app", "entry", "app", [(445, 410), (445, 490)])
    label("api-proxy", 465, 450, "内网 HTTP 8080 · /api/*", align="left")
    edge("app-to-db", "app", "database", [(235, 610), (235, 745)])
    label("database-protocol", 255, 661, "JDBC 3306", align="left")
    label("database-private", 255, 695, "不映射宿主端口", align="left")
    edge("app-to-uploads", "app", "uploads", [(655, 610), (655, 745)])
    label("image-write", 675, 661, "文件访问", align="left")
    label("image-policy", 675, 695, "后端鉴权", align="left")
    edge("app-to-ai", "app", "external-ai", [(810, 540), (930, 540)],
         dashed=True, color=AI_INK)
    label("ai-protocol", 1050, 435, "HTTPS 443", color=AI_INK)
    edge("host-to-backup", "host", "backup",
         [(890, 850), (910, 850), (910, 835), (930, 835)], dashed=True, color=ACCENT)
    label("backup-window", 1050, 725, "低峰受控备份", color=ACCENT)

    # The legend distinguishes process connections from external dependencies.
    edge("legend-main", None, None, [(60, 955), (130, 955)])
    label("legend-main-text", 150, 955, "请求 / 内部访问", color=MUTED, align="left")
    edge("legend-external", None, None, [(505, 955), (575, 955)], dashed=True)
    label("legend-external-text", 595, 955, "外部 AI / 备份复制", color=MUTED, align="left")
    label("legend-responses", 1140, 955, "响应路径省略", color=MUTED, align="right")
    return boxes, labels, edges


def main():
    write_outputs(
        "deployment-architecture", *make_deployment_scene(),
        title="图 4-3 GearFlow 单机容器部署架构",
        description=("拟采用的单主机 Docker Compose 部署：浏览器经 HTTPS 入口访问 Caddy，"
                     "Caddy 提供 Vue 静态产物并反代 Spring Boot；应用访问私有 MySQL 和图片持久卷，"
                     "受限调用外部 AI，数据库及图片在受控窗口备份至异机。"),
    )


if __name__ == "__main__":
    main()
