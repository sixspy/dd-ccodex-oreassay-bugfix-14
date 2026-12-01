window.OAGrades = {
  props: ["refreshKey"],
  data() { return { rows: [], err: "", loading: false, filter: "" }; },
  computed: {
    filtered() {
      const q = this.filter.trim().toLowerCase();
      if (!q) return this.rows;
      return this.rows.filter((r) => JSON.stringify(r).toLowerCase().includes(q));
    }
  },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      this.loading = true;
      try { this.rows = await OAApi.grades(); this.err = ""; }
      catch (e) { this.err = e.message; }
      finally { this.loading = false; }
    },
    rowClass(row) {
      // 映证口径：影子草案警示色不映绿；错类证（正式证压在未封样矿样上）标坏。
      if (row.cert_kind === "official" && row.status === "active" && row.sample_status !== "sealed") return "row-bad";
      if (row.cert_kind === "shadow" && row.status === "active") return "row-warn";
      const s = row.status;
      if (s === "sealed" || s === "locked" || s === "posted" || s === "released") return "row-ok";
      if (s === "draft" || s === "open" || s === "running") return "row-warn";
      if (s === "rejected" || s === "voided") return "row-bad";
      return "";
    }
  },
  template: `
  <div class="view-grades">
    <div class="view-head">
      <h2 class="section-title">品位证台账</h2>
      <input class="filter-input" v-model="filter" placeholder="筛选关键字…" />
    </div>
    <div class="msg err" v-if="err">{{ err }}</div>
    <p class="hint" v-if="loading">加载中…</p>
    <div class="table-wrap" v-else>
      <table class="data-table">
        <thead><tr><th>code</th><th>sample_code</th><th>cert_kind</th><th>cu_grade</th><th>status</th><th>sample_status</th></tr></thead>
        <tbody>
          <tr v-for="row in filtered" :key="row.id" :class="rowClass(row)">
            <td>{{ row.code }}</td><td>{{ row.sample_code }}</td><td>{{ row.cert_kind }}</td><td>{{ row.cu_grade }}</td><td>{{ row.status }}</td><td>{{ row.sample_status }}</td>
          </tr>
        </tbody>
      </table>
      <p class="foot" v-if="!filtered.length">暂无记录。</p>
      <p class="foot">共 {{ filtered.length }} 条 · 接口 /api/grades</p>
    </div>
    <section class="panel help">
      <h3>业务提示</h3>
      <p>矿批取样后须先封样冻结，才能出具正式品位证并回写交割吨位。</p>
      <p>扣湿锁定后方可交割；交割回写后方可发运放行。</p>
      <p>影子草案不计正式口径，待矿样封样求值恢复后可经 /api/grades/{id}/promote 同窗原子升正。</p>
      <p>正式证压在未封样矿样上即为错类映证，本页标红，总览单列异常不计绿。</p>
    </section>
  </div>`
};
