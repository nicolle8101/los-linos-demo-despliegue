/* Los Linos · Fase 8C1. Vista comprensible de contribuciones SHAP GUARDADAS.
   No predice, no modifica datos y no interpreta las contribuciones como causalidad. */
(function (root) {
  'use strict';
  const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  function analyze(result) {
    if(!root?.LLWaterfall || typeof root.LLWaterfall.build !== 'function')
      return {ok:false,reason:'No está disponible el módulo de explicación.'};
    // El validador 7F exige 23 claves, valores finitos, valor base y reconstrucción consistente.
    const plan=root.LLWaterfall.build(result);
    if(!plan.ok)return {ok:false,reason:plan.reason};
    const meaningful=plan.steps.filter(x=>Math.abs(x.value)>1e-12);
    return {
      ok:true,
      positive:meaningful.filter(x=>x.value>0).slice(0,3),
      negative:meaningful.filter(x=>x.value<0).slice(0,3),
      maxMagnitude:Math.max(...meaningful.map(x=>Math.abs(x.value)),1e-12)
    };
  }
  function group(title,items,maximum,negative){
    if(!items.length)return `<div class="shap-simple-group ${negative?'negative':''}"><h4>${esc(title)}</h4><p>No se identificaron aportes relevantes en esta dirección.</p></div>`;
    const rows=items.map((factor,index)=>{
      // Barra relativa a la contribución de mayor magnitud, NO porcentaje de riesgo.
      const width=(100*Math.abs(factor.value)/maximum).toFixed(2);
      const label=index===0?'Mayor influencia relativa en este grupo':'Influencia relativa menor';
      return `<div class="shap-simple-factor"><strong>${esc(factor.label)}</strong><div class="shap-simple-track" role="img" aria-label="${esc(factor.label)}: ${esc(label)}"><span class="shap-simple-fill" style="width:${width}%"></span></div><small>${esc(label)}</small></div>`;
    }).join('');
    return `<div class="shap-simple-group ${negative?'negative':''}"><h4>${esc(title)}</h4>${rows}</div>`;
  }
  function render(result){
    const plan=analyze(result);
    if(!plan.ok)return `<section class="shap-simple" aria-label="Explicación sencilla no disponible"><h3>¿Qué influyó en la evaluación?</h3><p>Los datos guardados no permiten mostrar una explicación resumida fiable. Revisa los detalles técnicos si tienes autorización.</p></section>`;
    return `<section class="shap-simple" aria-label="Factores influyentes en el resultado del modelo">
      <h3>¿Qué influyó en esta evaluación?</h3>
      <p>Estos factores ayudan a comprender el resultado estimado para este pedido.</p>
      <!-- 8C2C2: EXPLICACION SHAP PARA PERSONAL NO TECNICO -->
      <div class="shap-reading-guide" role="note">
        <strong>¿Cómo leer las barras?</strong>
        <p>Una barra más larga indica una mayor influencia relativa en el cálculo. No significa que ese factor tenga ese porcentaje de probabilidad.</p>
        <p>El grupo que aumenta el riesgo empuja la estimación hacia arriba; el que lo reduce la empuja hacia abajo, respecto del valor de referencia del modelo.</p>
        <p>Se muestran hasta tres factores de cada grupo. El análisis matemático completo conserva los 23 aportes.</p>
      </div>
      <div class="shap-simple-columns">
        ${group('Factores que aumentaron el riesgo estimado',plan.positive,plan.maxMagnitude,false)}
        ${group('Factores que redujeron el riesgo estimado',plan.negative,plan.maxMagnitude,true)}
      </div>
      <p class="shap-simple-disclaimer">Las barras comparan la magnitud de la influencia relativa; no son probabilidades ni porcentajes individuales de riesgo. Las contribuciones no demuestran causas reales de retrasos. Revisa también la procedencia de los datos.</p>
    </section>`;
  }
  const api=Object.freeze({analyze,render});
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  if(root)root.LLShapSimple=api;
})(typeof window!=='undefined'?window:null);
