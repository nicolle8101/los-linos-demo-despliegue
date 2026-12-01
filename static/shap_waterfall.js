/* Fase 7F — Waterfall explicativo local, sin dependencias de red.
   NO infiere ni reentrena: lee 23 contribuciones SHAP ya calculadas/guardadas.
   Con link='identity' las magnitudes representan diferencias de probabilidad.
*/
(function (root) {
  'use strict';
  const FEATURES = Object.freeze([
    'antiguedad_meses', 'linea_credito_max_soles', 'cantidad_panes_ciclo',
    'monto_credito_soles', 'saldo_pendiente_previo_soles', 'dias_atraso_previos',
    'ratio_linea_utilizada', 'pagos_incompletos_ult3m', 'tarifa_unitaria_soles',
    'es_temporada_escolar', 'es_fin_semana_o_feriado', 'estacion_anio_Otono',
    'estacion_anio_Primavera', 'estacion_anio_Verano', 'segmento_b2b_Colegio',
    'segmento_b2b_Fabrica', 'segmento_b2b_Jugueria', 'vuelta_reparto_2da_Vuelta',
    'vuelta_reparto_3ra_Vuelta', 'vuelta_reparto_Turno_Colegios',
    'modalidad_cobro_Diario_Yape', 'modalidad_cobro_Mensual_Boleta',
    'modalidad_cobro_Semanal_Sabado_Yape'
  ]);
  const LABELS = Object.freeze({
    antiguedad_meses:'Antigüedad del cliente (meses)',
    linea_credito_max_soles:'Línea de crédito (S/)',
    cantidad_panes_ciclo:'Cantidad de panes',
    monto_credito_soles:'Importe del pedido (S/)',
    saldo_pendiente_previo_soles:'Saldo previo (S/)',
    dias_atraso_previos:'Días de atraso anteriores',
    ratio_linea_utilizada:'Proporción de crédito utilizada',
    pagos_incompletos_ult3m:'Pagos incompletos (3 meses)',
    tarifa_unitaria_soles:'Tarifa por pan (S/)',
    es_temporada_escolar:'Temporada escolar',
    es_fin_semana_o_feriado:'Fin de semana/feriado',
    estacion_anio_Otono:'Estación: otoño',
    estacion_anio_Primavera:'Estación: primavera',
    estacion_anio_Verano:'Estación: verano',
    segmento_b2b_Colegio:'Segmento: colegio',
    segmento_b2b_Fabrica:'Segmento: fábrica',
    segmento_b2b_Jugueria:'Segmento: juguería',
    vuelta_reparto_2da_Vuelta:'Segunda vuelta',
    vuelta_reparto_3ra_Vuelta:'Tercera vuelta',
    vuelta_reparto_Turno_Colegios:'Turno colegios (histórico)',
    modalidad_cobro_Diario_Yape:'Pago diario Yape',
    modalidad_cobro_Mensual_Boleta:'Pago mensual boleta',
    modalidad_cobro_Semanal_Sabado_Yape:'Pago semanal Yape'
  });
  const CATEGORIES = Object.freeze(['estacion_anio', 'segmento_b2b', 'vuelta_reparto', 'modalidad_cobro']);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const percent = n => (n * 100).toFixed(2) + ' %';
  const pp = n => (n >= 0 ? '+' : '') + (n * 100).toFixed(3) + ' pp';
  function toNumber(value) {
    if(value === null || value === undefined || typeof value === 'boolean' || value === '') return NaN;
    const n=Number(value);
    return Number.isFinite(n) ? n : NaN;
  }
  function build(result) {
    const data=result?.datos_explicacion || {};
    const contributions=result?.contribuciones || data.contribuciones;
    const audit=result?.auditoria_shap || data.auditoria_shap || {};
    const base=toNumber(audit.valor_esperado);
    const prediction=toNumber(result?.risk_probability);
    if(!contributions || typeof contributions !== 'object' || Array.isArray(contributions))
      return {ok:false,reason:'Esta evaluación no conserva las 23 contribuciones individuales. No se inventará un Waterfall a partir de solo cinco factores.'};
    if(Object.keys(contributions).length !== FEATURES.length || FEATURES.some(name=>!Object.prototype.hasOwnProperty.call(contributions,name)))
      return {ok:false,reason:'El desglose guardado no coincide con las 23 columnas de OE1; se omite el gráfico por seguridad.'};
    if(!Number.isFinite(base) || !Number.isFinite(prediction) || prediction < 0 || prediction > 1)
      return {ok:false,reason:'No hay un valor base o una probabilidad válida para reconstruir el gráfico.'};
    const original=result?.variables_crudas || data.variables_crudas || {};
    const topFactors=result?.top_contributing_factors || data.factores_principales || [];
    const topByName=Object.fromEntries(topFactors.filter(x=>x && FEATURES.includes(x.feature)).map(x=>[x.feature,x]));
    const entries=FEATURES.map((name,index)=>{
      const value=toNumber(contributions[name]);
      const origin=CATEGORIES.find(key=>name.startsWith(key+'_'));
      let indicator=null;
      if(origin && Object.prototype.hasOwnProperty.call(original,origin)){
        indicator=(String(original[origin])===name.slice(origin.length+1))?1:0;
      }else if(origin && topByName[name] && [0,1].includes(Number(topByName[name].valor_transformado))){
        indicator=Number(topByName[name].valor_transformado);
      }
      return {name,index,label:LABELS[name],value,indicator,origin};
    });
    if(entries.some(x=>!Number.isFinite(x.value)))
      return {ok:false,reason:'Existen contribuciones SHAP no numéricas. El Waterfall no puede reconstruirse.'};
    const ranked=entries.sort((a,b)=>Math.abs(b.value)-Math.abs(a.value) || a.index-b.index);
    let cursor=base;
    const steps=ranked.map(row=>{
      const before=cursor;
      cursor+=row.value;
      return {...row,before,after:cursor};
    });
    const difference=Math.abs(cursor-prediction);
    // La probabilidad de la tabla de predicciones se conserva redondeada a 4 decimales.
    // Los 23 aportes se conservan redondeados a 8 decimales.
    if(difference>0.001)
      return {ok:false,reason:'El valor base y los 23 aportes NO reconstruyen la probabilidad guardada (diferencia mayor de 0.1 puntos porcentuales). No se mostrará un Waterfall inconsistente.'};
    return {ok:true,base,prediction,reconstructed:cursor,difference,steps};
  }
  function render(result) {
    const plan=build(result);
    if(!plan.ok) return `<section class="shap-waterfall waterfall-unavailable" aria-label="Waterfall no disponible"><h3>Waterfall SHAP completo</h3><p class="reference-warning">${esc(plan.reason)}</p></section>`;
    const values=[0,1,plan.base,plan.prediction,plan.reconstructed,
      ...plan.steps.flatMap(s=>[s.before,s.after])];
    let min=Math.min(...values), max=Math.max(...values);
    const pad=Math.max(0.025,(max-min)*0.035);
    min-=pad; max+=pad;
    const position=n=>Math.max(0,Math.min(100,((n-min)/(max-min))*100));
    const ticks=[0,.25,.5,.75,1].filter(n=>n>=min && n<=max);
    const grid=ticks.map(n=>`<span class="shap-waterfall-grid" style="left:${position(n).toFixed(4)}%"><span>${percent(n)}</span></span>`).join('');
    const marker=(n,label)=>`<div class="shap-waterfall-track"><span class="shap-waterfall-tickmark" style="left:${position(n).toFixed(4)}%" title="${esc(label)}: ${percent(n)}"></span></div>`;
    const rows=plan.steps.map(s=>{
      const left=position(Math.min(s.before,s.after));
      const right=position(Math.max(s.before,s.after));
      const indicator=s.origin?` · indicador ${s.indicator===null?'sin valor recuperable':s.indicator===1?'activo (1)':'inactivo (0)'}`:'';
      const detail=`${s.label}${indicator}; ${pp(s.value)}; acumulado ${percent(s.after)}`;
      return `<div class="shap-waterfall-row" role="listitem">
        <span class="shap-waterfall-feature" title="${esc(s.name)}">${esc(s.label)}${indicator?`<small>${esc(indicator)}</small>`:''}</span>
        <div class="shap-waterfall-track" title="${esc(detail)}"><span class="shap-waterfall-bar ${s.value>=0?'shap-waterfall-up':'shap-waterfall-down'}" style="left:${left.toFixed(4)}%;width:${Math.max(0,right-left).toFixed(4)}%"></span><span class="shap-waterfall-point" style="left:${position(s.after).toFixed(4)}%"></span></div>
        <span class="shap-waterfall-number ${s.value>=0?'shap-text-up':'shap-text-down'}">${pp(s.value)}<small>→ ${percent(s.after)}</small></span>
      </div>`;
    }).join('');
    return `<section class="shap-waterfall" aria-label="Waterfall de los 23 aportes SHAP">
      <h3>Waterfall SHAP — 23 columnas transformadas</h3>
      <p class="micro">Desde el valor base E[f(x)] se suman los 23 aportes de mayor a menor magnitud. Las barras rojas aumentan la salida del modelo; las verdes la reducen.</p>
      <div class="shap-waterfall-summary"><strong>Base: ${percent(plan.base)}</strong><strong>Reconstrucción: ${percent(plan.reconstructed)}</strong><strong>Predicción guardada: ${percent(plan.prediction)}</strong></div>
      <details class="shap-waterfall-details"><summary>Ver las 23 contribuciones y sus acumulados</summary>
      <div class="shap-waterfall-scroll" role="group" aria-label="Desglose matemático">
      <div class="shap-waterfall-plot"><div class="shap-waterfall-axis">${grid}</div>
        <div class="shap-waterfall-row shap-waterfall-anchor"><span class="shap-waterfall-feature">Valor base</span>${marker(plan.base,'Valor base')}<span class="shap-waterfall-number">${percent(plan.base)}</span></div>
        <div role="list">${rows}</div>
        <div class="shap-waterfall-row shap-waterfall-anchor"><span class="shap-waterfall-feature"><strong>Reconstrucción final</strong></span>${marker(plan.reconstructed,'Resultado reconstruido')}<span class="shap-waterfall-number"><strong>${percent(plan.reconstructed)}</strong></span></div>
      </div></div></details>
      <p class="micro">Diferencia reconstrucción–predicción guardada: ${(plan.difference*100).toFixed(5)} puntos porcentuales (posible redondeo). Los valores intermedios dependen del orden de las barras, no son probabilidades individuales ni demuestran causalidad. Esta visualización no modifica evaluaciones ni decisiones.</p>
    </section>`;
  }
  const api=Object.freeze({FEATURES,build,render});
  if(typeof module !== 'undefined' && module.exports) module.exports=api;
  if(root) root.LLWaterfall=api;
})(typeof window !== 'undefined'?window:null);
