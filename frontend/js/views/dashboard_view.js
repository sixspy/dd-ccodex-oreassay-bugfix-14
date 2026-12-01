window.OADashboard = {
  props: ["refreshKey"],
  data() { return { d: null, err: "" }; },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      try { this.d = await OAApi.dashboard(); this.err = ""; }
      catch (e) { this.err = e.message; }
    }
  },
  template: `
  <div class="view-dashboard">
    <h2 class="section-title">化验交割总览</h2>
    <div class="msg err" v-if="err">{{ err }}</div>
    <div class="banner-bad" v-if="d && d.misclassed_certs > 0">
      联查对账发现 {{ d.misclassed_certs }} 张错类映证（正式证压在未封样矿样上），已单列不计正式，请退样复检。
    </div>
    <div class="grid-cards" v-if="d">
      <div class="stat" v-for="s in statList" :key="s.k" :class="s.cls"><div class="k">{{ s.k }}</div><div class="v">{{ s.v }}</div></div>
    </div>
    <div class="panel" v-if="d">
      <h3>业务骨架</h3>
      <p>{{ d.skeleton }}</p>
      <h3>映证口径</h3>
      <p class="muted">正式证只计 official+在册且矿样已封样；影子草案单列不映绿；错类证单列异常。出证走「映证修链锁」，争用败方只留痕不写证。</p>
      <h3>H3 备择写路径</h3>
      <ul><li v-for="(h,i) in d.h3_candidates" :key="i">{{ h }}</li></ul>
      <h3>矿批状态分布</h3>
      <div class="grid-cards">
        <div class="stat" v-for="(v,k) in d.lots_by_status" :key="k">
          <div class="k">{{ k }}</div><div class="v">{{ v }}</div>
        </div>
      </div>
    </div>
  </div>`,
  computed: {
    statList() {
      if (!this.d) return [];
      const d = this.d;
      return [
        { k: "矿山", v: d.mines },
        { k: "矿批", v: d.ore_lots },
        { k: "已封样", v: d.samples_sealed },
        { k: "待封样", v: d.samples_draft },
        { k: "正式证", v: d.official_grade_certs },
        { k: "影子草案", v: d.shadow_grade_certs, cls: "stat-warn" },
        { k: "错类映证", v: d.misclassed_certs, cls: d.misclassed_certs > 0 ? "stat-bad" : "" },
        { k: "扣湿锁定", v: d.moisture_locked },
        { k: "交割回写", v: d.settle_posted },
        { k: "发运放行", v: d.ship_released },
        { k: "在检批次", v: d.assay_running },
        { k: "开放退样", v: d.open_rejects },
        { k: "化验台", v: d.lab_benches },
      ];
    },
  },
};
