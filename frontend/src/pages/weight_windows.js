        import {workspace} from '../workspace.js';
        import {el} from '../dom.js';

        const page = {
  "title": "按窗保留原始三路读数",
  "module": "三轴脉冲原始窗",
  "caption": "三轴脉冲原始窗",
  "detail": "每窗记录称重、风振、底座脉冲和折算雨量。探头偶尔晚报时可先录已有两路：先出仅供巡查的两路初筛分；晚到读数补进原窗后作废旧分并重算三路分，签认只认三路复核分。",
  "path": "/weight_windows",
  "columns": [
    {
      "name": "code",
      "label": "编号"
    },
    {
      "name": "gauge",
      "label": "秤架"
    },
    {
      "name": "probes",
      "label": "载荷／风振／底座"
    },
    {
      "name": "rain_mm",
      "label": "原始雨量 mm"
    },
    {
      "name": "protected",
      "label": "手工保留"
    },
    {
      "name": "state",
      "label": "数据状态"
    },
    {
      "name": "screening_score",
      "label": "两路初筛分（仅供巡查）"
    },
    {
      "name": "screening_limit",
      "label": "初筛阈值"
    },
    {
      "name": "screening_axes",
      "label": "初筛所用路序"
    },
    {
      "name": "review_score",
      "label": "三路复核分"
    },
    {
      "name": "review_token",
      "label": "复核分析号"
    }
  ],
  "layout": "stack",
  "view": "table",
  "actions": [
    {
      "name": "note_window",
      "label": "抄录三路脉冲",
      "path": "/weight_windows/note-window",
      "fields": [
        {
          "name": "code",
          "label": "观测窗编号",
          "kind": "text",
          "initial": "W-PULSE"
        },
        {
          "name": "gauge",
          "label": "秤架",
          "kind": "text",
          "initial": "G-SCI"
        },
        {
          "name": "probes",
          "label": "载荷／风振／底座",
          "kind": "json",
          "initial": [
            14,
            18,
            16
          ]
        },
        {
          "name": "rain_mm",
          "label": "原始雨量 mm",
          "kind": "float",
          "initial": 9.2
        }
      ],
      "help": "按路序三路定长；晚报的一路可先写 null，先用对应两路出巡查初筛分。",
      "roles": [
        "operator",
        "reviewer"
      ],
      "success": "已写入"
    },
    {
      "name": "amend_window",
      "label": "补录晚到读数",
      "path": "/weight_windows/amend-window",
      "fields": [
        {
          "name": "window_code",
          "label": "原始窗号",
          "kind": "text",
          "initial": "W-PULSE"
        },
        {
          "name": "axis",
          "label": "晚报路序（0／1／2）",
          "kind": "text",
          "initial": "1"
        },
        {
          "name": "value",
          "label": "晚到读数",
          "kind": "float",
          "initial": 0
        }
      ],
      "help": "补进原窗后旧两路初筛分随即失效，并排队三路重算；签认等新的三路分。",
      "roles": [
        "operator",
        "reviewer"
      ],
      "success": "已补录，等待三路重算"
    },
    {
      "name": "protect_window",
      "label": "标记人工保留窗",
      "path": "/weight_windows/protect-window",
      "fields": [
        {
          "name": "window_code",
          "label": "原始窗号",
          "kind": "text",
          "initial": "W-PULSE"
        },
        {
          "name": "protected",
          "label": "是否保持",
          "kind": "bool",
          "initial": true
        }
      ],
      "help": "人工观测保留期间不得剔除。",
      "roles": [
        "reviewer"
      ],
      "success": "已写入"
    }
  ]
};

        export const {title} = page;
        export const key = "weight_windows";
        export async function render(root, role) {
          await workspace(root, role, page);

        }
