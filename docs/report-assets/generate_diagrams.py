"""Rebuild the six Chinese architecture figures for the project report.

Requires Pillow and a Chinese font. Run from any working directory:
    python3 docs/report-assets/generate_diagrams.py
Optional: set REPORT_FONT to a local Chinese TrueType/OpenType font.
The script writes only the six PNGs next to this source file.
"""
from pathlib import Path
import math
import os
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent
FONT = os.environ.get('REPORT_FONT', '/System/Library/Fonts/Hiragino Sans GB.ttc')
W, H = 1800, 1120
BG = '#F4F7FB'
INK = '#162B45'
MUTED = '#56677D'
LINE = '#B7C5D5'
BLUE = '#2C67C7'
TEAL = '#177D82'
PURPLE = '#7250B5'
AMBER = '#A36918'
RED = '#B84B50'
WHITE = '#FFFFFF'
PALE_BLUE = '#EAF1FF'
PALE_TEAL = '#E5F5F2'
PALE_PURPLE = '#F1EBFB'
PALE_AMBER = '#FFF3DE'


def font(size):
    return ImageFont.truetype(FONT, size)


class Canvas:
    def __init__(self, number, title, subtitle):
        self.im = Image.new('RGB', (W, H), BG)
        self.d = ImageDraw.Draw(self.im)
        self.d.rounded_rectangle((54, 47, 128, 111), radius=16, fill=INK)
        self.text(91, 78, number, 28, WHITE, 'mm')
        self.text(151, 48, title, 43)
        self.text(151, 108, subtitle, 24, MUTED)

    def text(self, x, y, content, size=28, color=INK, anchor='lt'):
        self.d.text((x, y), str(content), font=font(size), fill=color, anchor=anchor)

    def multiline(self, x, y, lines, size=27, color=MUTED, gap=12, center=False):
        for i, line in enumerate(lines):
            self.text(x, y+i*(size+gap), line, size, color, 'mt' if center else 'lt')

    def card(self, box, title, lines=(), color=BLUE, fill=WHITE, title_size=31,
             body_size=26, dashed=False, center=False):
        x1,y1,x2,y2=box
        self.d.rounded_rectangle(box, radius=20, fill=fill, outline=None if dashed else LINE, width=2)
        if dashed:
            self.dash((x1+15,y1,x2-15,y1), color)
            self.dash((x1+15,y2,x2-15,y2), color)
            self.dash((x1,y1+15,x1,y2-15), color)
            self.dash((x2,y1+15,x2,y2-15), color)
        else:
            self.d.rounded_rectangle((x1,y1,x1+7,y2), radius=3, fill=color)
        if center:
            self.text((x1+x2)/2,y1+24,title,title_size,color,'mt')
            self.multiline((x1+x2)/2,y1+title_size+44,lines,body_size,MUTED,10,True)
        else:
            self.text(x1+27,y1+24,title,title_size,color)
            self.multiline(x1+27,y1+title_size+44,lines,body_size,MUTED,11)

    def dash(self, line, color=LINE, width=3, dash=14):
        x1,y1,x2,y2=line
        length=math.hypot(x2-x1,y2-y1)
        if not length:return
        for start in range(0,int(length),dash*2):
            end=min(start+dash,length)
            self.d.line((x1+(x2-x1)*start/length,y1+(y2-y1)*start/length,
                         x1+(x2-x1)*end/length,y1+(y2-y1)*end/length),fill=color,width=width)

    def arrow(self, points, color=LINE, width=4, dashed=False):
        for p,q in zip(points,points[1:]):
            if dashed:self.dash((*p,*q),color,width)
            else:self.d.line((*p,*q),fill=color,width=width)
        a,b=points[-2:]
        angle=math.atan2(b[1]-a[1],b[0]-a[0])
        head=14
        pts=[b,(b[0]-head*math.cos(angle-.5),b[1]-head*math.sin(angle-.5)),
             (b[0]-head*math.cos(angle+.5),b[1]-head*math.sin(angle+.5))]
        self.d.polygon(pts,fill=color)

    def pill(self,x,y,text,color=TEAL,fill=PALE_TEAL,size=23):
        width=self.d.textlength(text,font=font(size))+32
        self.d.rounded_rectangle((x,y,x+width,y+size+20),radius=12,fill=fill)
        self.text(x+16,y+10,text,size,color)

    def note(self, lines, y=1000):
        self.d.rounded_rectangle((55,y-18,1745,H-34),radius=16,fill='#E9EEF5')
        self.multiline(80,y,lines,24,MUTED,10)

    def save(self,name):
        self.im.save(OUT/name,optimize=True)


def ownership():
    c=Canvas('01','模块职责与团队分工','已确认的子域责任分配；业务实现与共同服务的就绪程度分别标注')
    columns=[(60,585,BLUE,PALE_BLUE,'M1 组','座位预约与空间主数据'),
             (637,1162,TEAL,PALE_TEAL,'M2 组','整室审批与正式身份'),
             (1214,1739,PURPLE,PALE_PURPLE,'M3 组','报修工单与通知审计')]
    for x1,x2,col,fill,name,sub in columns:
        c.d.rounded_rectangle((x1,187,x2,915),radius=24,fill=WHITE,outline=LINE,width=2)
        c.d.rounded_rectangle((x1+18,205,x2-18,320),radius=17,fill=fill)
        c.text((x1+x2)/2,224,name,38,col,'mt')
        c.text((x1+x2)/2,276,sub,25,MUTED,'mt')
    c.card((84,350,561,565),'M1 个人座位预约',['搜索、预约、编码签到','失约记录、统计与来源追溯'],BLUE,PALE_BLUE)
    c.pill(110,503,'已有业务实现',BLUE,WHITE)
    c.card((84,609,561,854),'D-02 空间主数据',['房间、座位、插座与开放时间','为其他业务提供稳定资源 ID'],BLUE,PALE_BLUE)
    c.pill(110,789,'已有 HTTP 提供方',BLUE,WHITE)
    c.card((661,350,1138,565),'M2 整室申请与审批',['申请资格、审批、整室占用','当前仅健康检查与前端说明'],TEAL,PALE_TEAL,dashed=True)
    c.pill(687,503,'业务待实现',AMBER,PALE_AMBER)
    c.card((661,609,1138,854),'D-01 正式身份与权限',['统一认证、院系与角色权限','课程测试账号是临时适配'],TEAL,PALE_TEAL,dashed=True)
    c.pill(687,789,'正式提供方待完成',AMBER,PALE_AMBER)
    c.card((1238,350,1715,565),'M3 报修工单',['派单、维修、验收、评价','通过网络请求 M1 下架与恢复'],PURPLE,PALE_PURPLE)
    c.pill(1264,503,'已有业务与联调实现',PURPLE,WHITE)
    c.card((1238,609,1715,854),'D-03 通知  D-04 审计',['共享消息送达与公共审计','工单自身历史不等于 D-04'],PURPLE,PALE_PURPLE,dashed=True)
    c.pill(1264,789,'共享提供方待完成',AMBER,PALE_AMBER)
    c.note(['D 子域分工已确认；接口、schema、公共前端细分及发布职责仍按各自评审记录管理。',
            '同一 Vue 应用由各组维护对应业务目录；公共布局、认证和 HTTP 改动需要协同评审。'],994)
    c.save('01-ownership.png')


def architecture():
    c=Canvas('02','整体运行架构','单仓库协作  ·  一个 Vue 应用  ·  四个独立 FastAPI 服务边界')
    c.card((260,181,1540,296),'浏览器中的一个 Vue 3 应用',['M1 座位页面  |  M2 说明入口  |  M3 工单页面  |  D-02 管理页面'],BLUE,WHITE,center=True)
    c.arrow([(900,299),(900,343)],BLUE)
    c.card((360,347,1440,462),'公开 HTTP 入口',['开发使用 Vite 代理；部署使用 Nginx；内部写回接口不暴露给浏览器'],TEAL,PALE_TEAL,center=True,body_size=25)
    xs=[60,500,940,1380]
    centers=[240,680,1120,1560]
    cols=[BLUE,TEAL,PURPLE,AMBER]
    for i,xc in enumerate(centers):
        c.arrow([(xc,520),(xc,553)],cols[i],dashed=i==1)
    c.d.line((240,520,1560,520),fill=LINE,width=3)
    c.d.line((900,465,900,520),fill=LINE,width=3)
    specs=[('M1 API :3101',['座位预约、签到','来源阻断与统计'],'m1 数据域'),
           ('M2 API :3102',['服务壳已存在','申请审批待实现'],'m2 数据域 待实现'),
           ('M3 API :3103',['工单状态机','维修同步与重试'],'m3 数据域'),
           ('D API :3104',['D-02 已实现','正式 D-01/03/04 待完成'],'d 数据域')]
    for i,(x,(title,lines,data)) in enumerate(zip(xs,specs)):
        c.card((x,556,x+360,748),title,lines,cols[i],WHITE,title_size=29,body_size=24,dashed=i==1,center=True)
        c.arrow([(x+180,752),(x+180,794)],cols[i],dashed=i==1)
        c.card((x,797,x+360,909),data,[],cols[i],['#EAF1FF','#E5F5F2','#F1EBFB','#FFF3DE'][i],title_size=28,dashed=i==1,center=True)
    c.text(900,940,'PostgreSQL 可共用实例，但 schema 与账号边界隔离；M3 的 SQLite 仅限开发与测试。',25,MUTED,'mt')
    c.note(['各服务拥有独立 ASGI 入口；跨服务只通过 HTTP，不导入对方业务内部或直接访问对方数据表。',
            '虚线表示尚未实现的业务链路；服务能够启动或返回健康检查，不等于业务依赖已经就绪。'],1010)
    c.save('02-architecture.png')


def m1_flow():
    c=Canvas('03','个人座位预约与时间规则','资源事实来自 D-02；预约、冲突判断、签到与失约记录由 M1 负责')
    boxes=[(55,205,428,382),(495,205,868,382),(935,205,1308,382),(1375,205,1748,382)]
    labels=[('选择时段',['学生筛选空闲座位','可选择需要插座']),('读取 D-02',['房间与座位主数据','检查开放日和可用性']),('M1 校验并写入',['本人及院系权限','时段冲突、幂等预约']),('查看与签到',['我的预约与详情','输入本房间当日编码'])]
    for b,(t,ls) in zip(boxes,labels):c.card(b,t,ls,BLUE,WHITE,title_size=30,body_size=26,center=True)
    for i in range(3):c.arrow([(boxes[i][2]+7,293),(boxes[i+1][0]-8,293)],BLUE)
    c.text(70,447,'以预约开始时刻 T 为基准',31)
    c.text(1710,451,'时间轴为示意，非等比例',22,MUTED,'rt')
    c.d.line((190,652,1610,652),fill=LINE,width=7)
    c.d.line((680,652,1605,652),fill=TEAL,width=9)
    xs=[190,680,1135,1605]
    times=['T - 15 分钟','T 开始','T + 10 分钟','T + 15 分钟']
    for x,t,col in zip(xs,times,[BLUE,TEAL,AMBER,RED]):
        c.d.ellipse((x-11,641,x+11,663),fill=col)
        c.text(x,602,t,29,col,'mt')
    c.d.rounded_rectangle((675,508,1595,567),radius=15,fill=PALE_TEAL)
    c.text(1135,522,'可签到窗口 [T, T + 15 分钟)',29,TEAL,'mt')
    c.card((55,700,420,892),'首次提醒事件',['预约开始前提醒','实际送达依赖 D-03'],BLUE,PALE_BLUE,title_size=29,body_size=25,center=True)
    c.card((497,700,862,892),'签到成功',['本人 + 正确编码','取消后续未送出提醒'],TEAL,PALE_TEAL,title_size=29,body_size=25,center=True)
    c.card((939,700,1304,892),'再次提醒事件',['仅尚未签到时产生','过时提醒会被抑制'],AMBER,PALE_AMBER,title_size=29,body_size=25,center=True)
    c.card((1381,700,1746,892),'仍未签到则失约',['NO_SHOW 并释放座位','记录一次违约与出站事件'],RED,'#FCECED',title_size=29,body_size=24,center=True)
    c.note(['M1 已实现调度与可靠出站事件；D-03 真实通知和 D-04 共享审计仍待提供方集成。',
            'API 时间使用 UTC，业务区间为 [开始, 结束)；页面按上海时区展示。签到截止点不包含在窗口内。'],994)
    c.save('03-m1-flow.png')


def writeback():
    c=Canvas('05','跨模块状态写回与多来源追溯','状态写回由后端服务发起；释放一个来源，不会解除其他来源仍生效的限制')
    c.card((60,200,530,396),'M2 整室审批',['审批结果形成整室占用','当前调用方业务待实现'],TEAL,PALE_TEAL,dashed=True)
    c.card((60,452,530,648),'M3 维修工单',['开工下架、验收后释放','已有网络适配与重试'],PURPLE,PALE_PURPLE)
    c.arrow([(539,298),(704,298),(704,423),(784,423)],TEAL,dashed=True)
    c.arrow([(539,550),(704,550),(704,493),(784,493)],PURPLE)
    c.text(616,368,'HTTP',27,MUTED,'mt')
    c.card((790,235,1240,650),'M1 统一受理写回',['稳定 roomId','sourceSystem + sourceId','递增 revision','ACTIVE 或 RELEASED','校验权限、版本与幂等'],BLUE,WHITE,title_size=31,body_size=27)
    c.arrow([(1247,444),(1368,444)],BLUE)
    c.card((1375,285,1740,600),'M1 可预约结果',['个人预约占用','整室占用限制','维修限制','保留每次变更来源'],BLUE,PALE_BLUE,title_size=29,body_size=26)
    c.text(70,717,'示例  同一房间有两个有效维修来源',31)
    c.card((65,785,552,948),'工单 A 解除限制',['M3 / sourceId A → RELEASED'],PURPLE,PALE_PURPLE,title_size=29,body_size=25,center=True)
    c.card((656,785,1143,948),'工单 B 仍在维修',['M3 / sourceId B = ACTIVE'],PURPLE,PALE_PURPLE,title_size=29,body_size=25,center=True)
    c.card((1247,785,1734,948),'房间仍不可预约',['B 的限制与其他来源均保留'],RED,'#FCECED',title_size=29,body_size=25,center=True)
    c.text(603,849,'+',44,MUTED,'mm')
    c.arrow([(1154,866),(1235,866)],RED)
    c.note(['前端只展示结果与等待状态，不直接串联多个服务来完成审批或维修一致性操作。',
            '来源、版本和网络鉴权共同约束写回；M3 真实链路有历史验证，正式共享身份仍待集成。'],1010)
    c.save('05-writeback.png')


def m3_flow():
    c=Canvas('04','报修工单与维修回执状态机','进入维修中和关闭工单都要等待 M1 确认；界面不能把请求已发送当成状态已生效')
    xs=[55,500,945,1390]
    top=[('SUBMITTED','已提交报修',['报修人描述问题'],PURPLE,PALE_PURPLE),
         ('ASSIGNED','已派单',['管理员选择维修人员'],PURPLE,PALE_PURPLE),
         ('BLOCK_PENDING','等待下架回执',['M3 向 M1 请求阻断'],AMBER,PALE_AMBER),
         ('IN_PROGRESS','维修中',['M1 确认后才进入'],TEAL,PALE_TEAL)]
    for x,(code,title,lines,col,fill) in zip(xs,top):
        c.card((x,225,x+355,450),title,[code]+lines,col,fill,title_size=30,body_size=23,center=True)
    for i in range(3):c.arrow([(xs[i]+364,336),(xs[i+1]-11,336)],AMBER if i==2 else PURPLE)
    c.text(1330,277,'回执',24,AMBER,'mt')
    c.arrow([(1567,455),(1567,625)],TEAL)
    c.text(1660,521,'提交完工',26,TEAL,'mt')
    bottom=[(500,'CLOSED','工单完成',['M1 确认本来源已释放'],TEAL,PALE_TEAL),
            (945,'RELEASE_PENDING','等待恢复回执',['M3 请求解除本工单限制'],AMBER,PALE_AMBER),
            (1390,'PENDING_ACCEPTANCE','等待验收',['报修人或合规管理员验收'],PURPLE,PALE_PURPLE)]
    for x,code,title,lines,col,fill in bottom:
        c.card((x,632,x+355,857),title,[code]+lines,col,fill,title_size=30,body_size=22,center=True)
    c.arrow([(1380,742),(1312,742)],PURPLE)
    c.text(1348,680,'通过',24,PURPLE,'mt')
    c.arrow([(935,742),(866,742)],AMBER)
    c.text(900,680,'回执',24,AMBER,'mt')
    c.card((55,632,410,857),'补充动作',['可重派、取消和一次评价','验收拒绝则返回维修中','同步失败可重试'],BLUE,WHITE,title_size=29,body_size=23,center=True)
    c.pill(547,499,'待回执期间如实显示等待；同步失败不伪装为成功',AMBER,PALE_AMBER,26)
    c.note(['动作使用后端 allowedActions 和 version；M3 自身工单历史不等于共享 D-04 审计服务。',
            '已实现 M3 与真实 M1 / D-02 的网络适配；正式 D-01、D-03、D-04 仍是待集成依赖。'],994)
    c.save('04-m3-flow.png')


def delivery():
    c=Canvas('06','检查与交付流水线','代码检查、测试部署和生产发布是不同阶段；健康检查不等于业务验收')
    c.text(65,192,'分支提交与 Pull Request',31)
    boxes=[(65,250,535,455),(665,250,1135,455),(1265,250,1735,455)]
    specs=[('提交或 PR',['检查需求、契约与改动范围','不自动获得合并权限']),
           ('CI 检查与构建',['bash scripts/check.sh','校验 Compose 并构建镜像']),
           ('人工评审后合入 develop',['评审跨模块与共享改动','冲突处理和合并按团队规则'])]
    for b,(t,ls) in zip(boxes,specs):c.card(b,t,ls,BLUE,PALE_BLUE,title_size=29,body_size=25,center=True)
    for i in range(2):c.arrow([(boxes[i][2]+8,352),(boxes[i+1][0]-12,352)],BLUE)
    c.arrow([(1500,461),(1500,519),(250,519),(250,590)],TEAL)
    c.text(500,549,'develop 推送触发独立测试部署流程',29,TEAL)
    dx=[65,409,753,1097,1441]
    specs=[('重新检查',['根检查与部署测试','Compose 配置检查']),
           ('发布镜像',['API / Web → GHCR','记录 SHA 与 digest']),
           ('部署测试环境',['只消费通过检查的镜像','环境并发锁防止重叠']),
           ('健康与激活检查',['服务存活、版本识别','失败处理见部署脚本']),
           ('业务验收证据',['真实身份和跨服务流程','另行验证与记录'])]
    for x,(t,ls) in zip(dx,specs):c.card((x,604,x+294,837),t,ls,TEAL,PALE_TEAL,title_size=26,body_size=22,center=True)
    for i in range(4):c.arrow([(dx[i]+302,720),(dx[i+1]-9,720)],TEAL,dashed=i==3)
    c.pill(65,887,'失败的检查会阻止后续发布与测试部署',RED,'#FCECED',25)
    c.pill(998,887,'生产发布须人工批准与回退验收',AMBER,PALE_AMBER,25)
    c.note(['CI 对提交与 PR 执行检查；develop 部署工作流再次校验、发布镜像，再部署到 staging。',
            '图示说明仓库中的流水线机制；不代表本次报告重新部署，也不证明当前全部业务已经上线。'],994)
    c.save('06-delivery.png')


if __name__ == '__main__':
    for draw in (ownership, architecture, m1_flow, m3_flow, writeback, delivery):
        draw()
    print('Generated 6 report diagrams in', OUT)
