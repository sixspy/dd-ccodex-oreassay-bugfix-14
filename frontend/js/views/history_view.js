window.OAHistory = {
  props: ["refreshKey"],
  data() { return { timeline: null, err: "", tab: "changes" }; },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      try { this.timeline = await OAApi.timeline(); this.err = ""; }
      catch (e) { this.err = e.message; }
    },
    fmtTs(ts) { if (!ts) return "—"; return new Date(ts * 1000).toLocaleString("zh-CN"); },
    auditClass(row) {
      // 映证修链争用败阵的只痕标坏，便于沿革对账。
      if (row.action === "grade.contention" || row.action === "grade.chain_reject") return "row-bad";
      return "";
    }
  },
  template: `
  <div class="view-history">
    <h2 class="section-title">变更与审计时间线</h2>
    <div class="msg err" v-if="err">{{ err }}</div>
    <div class="tabs" v-if="timeline">
      <button type="button" :class="{'active': tab==='changes'}" @click="tab='changes'">字段变更</button>
      <button type="button" :class="{'active': tab==='audits'}" @click="tab='audits'">审计动作</button>
      <button type="button" :class="{'active': tab==='locks'}" @click="tab='locks'">修链锁痕</button>
    </div>
    <table class="data-table" v-show="timeline && tab==='changes'">
      <thead><tr><th>实体</th><th>字段</th><th>旧值</th><th>新值</th><th>操作者</th><th>时间</th></tr></thead>
      <tbody>
        <tr v-for="row in (timeline && timeline.changes) || []" :key="'c'+row.id">
          <td>{{ row.entity_type }}/{{ row.entity_id }}</td>
          <td>{{ row.field_name }}</td>
          <td>{{ row.old_value }}</td>
          <td>{{ row.new_value }}</td>
          <td>{{ row.actor }}</td>
          <td>{{ fmtTs(row.created_at) }}</td>
        </tr>
      </tbody>
    </table>
    <table class="data-table" v-show="timeline && tab==='audits'">
      <thead><tr><th>操作者</th><th>动作</th><th>目标</th><th>说明</th><th>时间</th></tr></thead>
      <tbody>
        <tr v-for="row in (timeline && timeline.audits) || []" :key="'a'+row.id" :class="auditClass(row)">
          <td>{{ row.actor }}</td>
          <td>{{ row.action }}</td>
          <td>{{ row.target }}</td>
          <td>{{ row.detail }}</td>
          <td>{{ fmtTs(row.created_at) }}</td>
        </tr>
      </tbody>
    </table>
    <table class="data-table" v-show="timeline && tab==='locks'">
      <thead><tr><th>资源键</th><th>持有者</th><th>动作</th><th>事由</th><th>时间</th></tr></thead>
      <tbody>
        <tr v-for="row in (timeline && timeline.locks) || []" :key="'l'+row.id">
          <td>{{ row.resource_key }}</td>
          <td>{{ row.holder }}</td>
          <td>{{ row.action }}</td>
          <td>{{ row.reason }}</td>
          <td>{{ fmtTs(row.created_at) }}</td>
        </tr>
      </tbody>
    </table>
    <section class="panel help">
      <h3>业务提示</h3>
      <p>「映证修链锁」争用败方只留审计痕（grade.contention / grade.chain_reject），证册不动；锁痕与审计、字段变更同窗联查对账。</p>
    </section>
  </div>`
};
