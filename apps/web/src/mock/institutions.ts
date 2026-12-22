/**
 * Mock 机构目录。与真后端 `GET /api/institutions` 同构：
 * 8 个部门、每个部门若干口径、每个口径可能挂多个数据源（三级 IA）。
 *
 * 关键点：**同一个口径可以有多个数据源**（例如增值电信既能打工信部实时接口、
 * 也能走重庆信用中国旁路），所以这里每条渠道都用新契约的
 * `sources[]` 表达，页面不再依赖单个 `source_id`。
 *
 * 只用于 `VITE_USE_MOCK=1`：界面在这里看到的形态，和接真后端时一致。
 */
import type { Institution, QuickSourceSpec } from '@/api/types'

/** miit 的演示 placeholder 多给一个触发失败态的关键词，方便一键看到 captcha_failed */
const ICP_PLACEHOLDER = 'baidu.com 或 北京百度网讯科技有限公司 或 captcha-demo'

/** 单个源：常见形态收在几个小工厂里，避免每条渠道重复写一堆布尔 */
function autoSource(id: string, label: string, note: string): QuickSourceSpec {
  return { id, label, available: true, auto: true, realtime: true, captcha: 'none', note }
}

function snapshotSource(id: string, label: string, note: string): QuickSourceSpec {
  return { id, label, available: true, auto: true, realtime: false, captcha: 'none', note }
}

function manualSource(id: string, label: string, note: string, captcha = 'img_char'): QuickSourceSpec {
  return { id, label, available: true, auto: false, realtime: true, captcha, note }
}

export const MOCK_INSTITUTIONS: Institution[] = [
  {
    id: 'miit',
    label: '工业和信息化部',
    short: '工信部',
    desc: 'ICP 备案、增值电信许可',
    accent: 'lapis',
    available: true,
    channels: [
      {
        id: 'icp_web',
        label: '网站备案',
        desc: '按域名 / 单位名称 / 备案号查',
        placeholder: ICP_PLACEHOLDER,
        source_id: 'miit_icp',
        available: true,
        caveats: ['空结果不等于未备案：公示存在时间差', '现场需要过滑块验证码，单次 8–40 秒'],
        sources: [manualSource('miit_icp', '工信部实时查询', '按域名需现场过滑块验证码', 'slider_gap')],
      },
      {
        id: 'icp_app',
        label: 'APP 备案',
        desc: '按 APP 名称或主办单位查',
        placeholder: '微信 或 北京百度网讯科技有限公司',
        source_id: 'miit_icp',
        available: true,
        caveats: ['APP 备案与网站备案分表，需要分别查'],
        sources: [manualSource('miit_icp', '工信部实时查询', 'APP 备案与网站备案分开检索', 'slider_gap')],
      },
      {
        id: 'icp_mapp',
        label: '小程序备案',
        desc: '按小程序名称查',
        placeholder: '小程序名称',
        source_id: 'miit_icp',
        available: true,
        caveats: ['小程序备案 2024 年起才强制，早期主体可能没有'],
        sources: [manualSource('miit_icp', '工信部实时查询', '小程序备案列表', 'slider_gap')],
      },
      {
        id: 'icp_kapp',
        label: '快应用备案',
        desc: '按快应用名称查',
        placeholder: '快应用名称',
        source_id: 'miit_icp',
        available: true,
        caveats: ['快应用生态较小，命中率低'],
        sources: [manualSource('miit_icp', '工信部实时查询', '快应用备案列表', 'slider_gap')],
      },
      {
        id: 'icp_black',
        label: '违法违规网站',
        desc: '按域名查违法违规公示',
        placeholder: 'bad-site.example',
        source_id: 'miit_icp',
        available: true,
        caveats: ['违法违规公示为黑名单口径，空结果代表不在名单内'],
        sources: [manualSource('miit_icp', '工信部黑名单', '违法违规网站公示名单', 'slider_gap')],
      },
      {
        id: 'vatsc',
        label: '增值电信业务许可',
        desc: '按许可证号 / 企业全称 / 统一社会信用代码查',
        placeholder: 'B1.B2-20235609 或 统一社会信用代码',
        source_id: 'vatsc',
        available: true,
        caveats: [
          '工信部实时查询：按图输入动态长度验证码（可能为 7 位），3 分钟内有效',
          '许可证号、企业全称、统一社会信用代码均查工信部同一实时源',
        ],
        sources: [manualSource('vatsc', '工信部实时查询', '工信部实时状态；验证码按图片输入')],
      },
      {
        id: 'vatsc_batch',
        label: '发放名单',
        desc: '按企业名称查增值电信发放名单',
        placeholder: '公司全称',
        source_id: 'vatsc_batch',
        available: true,
        caveats: ['名单类口径的字段是「申请事项 / 名单分节 / 批次」，与实时接口不同'],
        sources: [snapshotSource('vatsc_batch', '工信部发放名单', '按批次公示的索引快照')],
      },
    ],
  },
  {
    id: 'cac',
    label: '国家互联网信息办公室',
    short: '网信办',
    desc: '算法、深度合成、生成式 AI 备案',
    accent: 'cyan',
    available: true,
    channels: [
      {
        id: 'algorithm',
        label: '算法备案',
        desc: '互联网信息服务算法备案（新技术新应用备案系统）',
        placeholder: '算法名称或主体名称',
        source_id: 'cac_filing',
        available: true,
        caveats: [
          '按主体名称 / 备案编号 / 产品名做关键词模糊匹配，未命中不代表未备案（可能名称写法不同）',
          '五类备案分属五个列表，一次查询会并发打五次接口',
        ],
        sources: [snapshotSource('cac_filing', '网信办备案索引', '索引快照，每 24 小时全量刷新')],
      },
      {
        id: 'deep_synthesis',
        label: '深度合成备案',
        desc: '深度合成服务算法备案',
        placeholder: '算法名称或主体名称',
        source_id: 'cac_filing',
        available: true,
        caveats: ['与算法备案分列表，需要单独查'],
        sources: [snapshotSource('cac_filing', '网信办备案索引', '深度合成备案列表')],
      },
      {
        id: 'genai',
        label: '生成式 AI 备案',
        desc: '生成式人工智能服务备案 / 登记',
        placeholder: '模型或服务名称',
        source_id: 'cac_filing',
        available: true,
        caveats: ['生成式 AI 分「备案」与「登记」两类，结果里会标注'],
        sources: [snapshotSource('cac_filing', '网信办备案索引', '生成式 AI 备案列表')],
      },
      {
        id: 'blockchain',
        label: '区块链备案',
        desc: '区块链信息服务备案',
        placeholder: '服务或主体名称',
        source_id: 'cac_filing',
        available: true,
        caveats: ['区块链备案列表更新频率低'],
        sources: [snapshotSource('cac_filing', '网信办备案索引', '区块链备案列表')],
      },
    ],
  },
  {
    id: 'mps',
    label: '公安部',
    short: '公安备案',
    desc: '公安联网备案',
    accent: 'indigo',
    available: true,
    channels: [
      {
        id: 'mps_beian',
        label: '联网备案',
        desc: '按网站域名查公安联网备案',
        placeholder: 'baidu.com',
        source_id: 'mps_beian',
        available: true,
        caveats: ['点选文字验证码需要人工过码一次', '同一响应可能混多个网站，按类别分组展示'],
        sources: [manualSource('mps_beian', '公安部联网备案', '需人工点选文字验证码', 'click_word')],
      },
    ],
  },
  {
    id: 'samr',
    label: '国家市场监督管理总局',
    short: '市场监管',
    desc: '食品生产 / 经营许可、医疗器械经营',
    accent: 'amber',
    available: true,
    channels: [
      {
        id: 'food_production',
        label: '食品生产许可',
        desc: '按企业名称或许可证号查',
        placeholder: '公司全称',
        source_id: 'samr_food',
        available: true,
        caveats: ['按省分散公示，覆盖不完整'],
        sources: [
          autoSource('samr_food', '市场监管总局', '按省分散公示'),
          autoSource('cq_credit', '重庆信用中国', '仅重庆主体'),
        ],
      },
      {
        id: 'food_business',
        label: '食品经营许可',
        desc: '按企业名称或许可证号查',
        placeholder: '公司全称',
        source_id: 'cq_credit',
        available: true,
        caveats: ['当前只有重庆旁路，非重庆主体查不到'],
        sources: [autoSource('cq_credit', '重庆信用中国', '仅重庆主体')],
      },
      {
        id: 'medical_device',
        label: '医疗器械经营备案',
        desc: '按企业名称查经营备案',
        placeholder: '公司全称',
        source_id: 'nmpa_device',
        available: true,
        caveats: ['药监局站点已升级瑞数风控，偶尔会被拦，空结果不代表无资质'],
        sources: [
          autoSource('nmpa_device', '国家药监局', '站点风控不稳定：可能 0 条或被 blocked'),
          autoSource('cq_credit', '重庆信用中国', '仅重庆主体'),
        ],
      },
    ],
  },
  {
    id: 'nmpa',
    label: '国家药品监督管理局',
    short: '药监局',
    desc: '医疗器械注册与生产备案',
    accent: 'violet',
    available: true,
    channels: [
      {
        id: 'medical_device',
        label: '器械经营备案',
        desc: '按企业名称查经营备案',
        placeholder: '公司全称',
        source_id: 'nmpa_device',
        available: true,
        caveats: ['瑞数风控间歇性拦截：被拦时不是「无此资质」'],
        sources: [
          autoSource('nmpa_device', '国家药监局', '站点风控不稳定'),
          autoSource('cq_credit', '重庆信用中国', '仅重庆主体'),
        ],
      },
    ],
  },
  {
    id: 'customs',
    label: '海关总署',
    short: '海关',
    desc: '报关单位备案、企业信用等级',
    accent: 'teal',
    available: true,
    channels: [
      {
        id: 'customs_credit',
        label: '企业信用等级',
        desc: '按企业名称查 AEO / 信用等级',
        placeholder: '公司全称',
        source_id: 'customs_credit',
        available: true,
        caveats: ['需要海关注册编码或企业全称'],
        sources: [autoSource('customs_credit', '海关总署信用公示', '需要海关注册编码')],
      },
      {
        id: 'customs_declaration',
        label: '报关单位备案',
        desc: '按企业名称或海关注册编码查',
        placeholder: '公司全称 或 10 位注册编码',
        source_id: 'customs_credit',
        available: true,
        caveats: ['备案与信用等级同源不同表'],
        sources: [autoSource('customs_credit', '海关总署信用公示', '报关单位备案列表')],
      },
    ],
  },
  {
    id: 'mct',
    label: '文化和旅游部',
    short: '文旅部',
    desc: '网络文化经营许可证',
    accent: 'rose',
    available: true,
    channels: [
      {
        id: 'culture_operation',
        label: '网络文化经营许可',
        desc: '按企业名称或许可证号查',
        placeholder: '公司全称',
        source_id: 'mct_culture',
        available: true,
        caveats: ['分省公示，可能缺少部分省份'],
        sources: [
          autoSource('mct_culture', '文旅部公示', '分省公示'),
          autoSource('cq_credit', '重庆信用中国', '仅重庆主体'),
        ],
      },
    ],
  },
  {
    id: 'nrta',
    label: '国家广播电视总局',
    short: '广电总局',
    desc: '广播电视节目制作经营许可',
    accent: 'orange',
    available: true,
    channels: [
      {
        id: 'radio_tv',
        label: '节目制作经营许可',
        desc: '按企业名称查许可证',
        placeholder: '公司全称',
        source_id: 'nrta_radio_tv',
        available: true,
        caveats: ['仅覆盖持证机构'],
        sources: [autoSource('nrta_radio_tv', '广电总局公示', '仅持证机构名单')],
      },
    ],
  },
]
