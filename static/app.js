/* Interfaz vanilla JavaScript; nunca representa predicciones de demostración como reales. */
let csrf = document.querySelector('meta[name="csrf-token"]').content;
let currentUser = null;
let managedUsers = [];
let clients = [];
let selectedClientId = null;
let orders = [];
let managedPayments = [];
let eligibleOrderId = null;
let latestSavedRequest = 0;
let catalogs = {vueltas: []};
const historical = {offset:0, limit:15, total:0, selectedCode:null};
const $ = id => document.getElementById(id);
const currency = n => new Intl.NumberFormat('es-PE',{style:'currency',currency:'PEN'}).format(Number(n));
const esc = v => String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

// Fase 7Q: impedir solicitudes de escritura idénticas simultáneas en ESTA pestaña.
// No es idempotencia de servidor: después de un corte de red hay que consultar
// el historial antes de intentar repetir una cobranza o autorización.
const pendingMutations = new Set();
async function api(url, options={}) {
  const method=String(options.method||'GET').toUpperCase();
  const isMutation=!['GET','HEAD','OPTIONS'].includes(method);
  const mutationKey=isMutation ? `${method}\u0000${url}\u0000${String(options.body??'')}` : null;
  if(mutationKey && pendingMutations.has(mutationKey)) {
    throw new Error('Esta misma operación ya se está procesando. Comprueba el resultado antes de volver a enviarla.');
  }
  if(mutationKey)pendingMutations.add(mutationKey);
  try{
    const req = {...options, credentials:'same-origin', headers: {'Content-Type':'application/json', ...(isMutation ? {'X-CSRF-Token':csrf}:{}), ...(options.headers||{})}};
    let response;
    try{response=await fetch(url,req);}
    catch(err){
      if(err instanceof TypeError)throw new Error('No se pudo confirmar la respuesta del servidor. Revisa el historial de operaciones antes de reintentar para evitar duplicados.');
      throw err;
    }
    let data; try {data=await response.json();} catch {data={detail:'Respuesta no válida del servidor'};}
    if (!response.ok) {
      const detail = data.detail;
      throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail||data));
    }
    return data;
  } finally {
    if(mutationKey)pendingMutations.delete(mutationKey);
  }
}
function notify(message, error=false) {
  const n=$('notice');
  n.textContent=message;
  n.className='notice'+(error?' error':'');
  n.setAttribute('role',error?'alert':'status');
  n.setAttribute('aria-live',error?'assertive':'polite');
  if(error)n.focus({preventScroll:true});
  window.scrollTo({top:0,behavior:'smooth'});
}
function setSession(user){
  if(!user || user.id_usuario!==currentUser?.id_usuario){
    // Invalidar respuestas pendientes y borrar evidencia privada al cambiar usuario.
    latestSavedRequest++;
    eligibleOrderId = null;
    $('pred-input-info').innerHTML='';
    $('pred-result').innerHTML='';
    $('saved-evaluation-result').innerHTML='';
    $('authorization-form').classList.add('hidden');
    $('decision-audit-panel').classList.add('hidden');
    // No dejar justificaciones privadas en el DOM al cerrar sesión o cambiar cuenta.
    $('audit-status').textContent='Consulta exclusiva del propietario.';
    $('audit-body').innerHTML='<tr><td colspan="6">No se han consultado registros.</td></tr>';
    $('audit-metrics').textContent='';
    $('audit-exception-status').textContent='Consulta exclusiva del propietario.';
    $('audit-exception-metrics').textContent='';
    $('audit-exception-body').innerHTML='<tr><td colspan="4">Sin consultar.</td></tr>';
    $('users-body').innerHTML='<tr><td colspan="5">Sin consultar.</td></tr>';
    managedUsers=[];
    hideOneTimeSecret();
    $('client-edit-form').classList.add('hidden');
    $('client-status-form').classList.add('hidden');
    $('order-edit-form').classList.add('hidden');
    $('order-status-form').classList.add('hidden');
    $('order-agreement-form').classList.add('hidden');
    $('order-detail-panel').classList.add('hidden');
    // La declaración opcional no debe persistir en un formulario tras cambiar cuenta.
    $('order-form').reset();
    $('order-agreement-form').reset();
    $('payment-adjust-form').classList.add('hidden');
    selectedClientId = null;
    $('user-edit-form').classList.add('hidden');
    $('user-edit-help').classList.remove('hidden');
    $('audit-count').textContent='—';
    $('audit-action').innerHTML='<option value="">Todas las acciones</option>';
    if(!user)activateTab('resumen');
  }
  currentUser=user;
  $('login-screen').classList.toggle('hidden',!!user);
  $('workspace').classList.toggle('hidden',!user);
  $('logout').classList.toggle('hidden',!user);
  $('account-link').classList.toggle('hidden',!user);
  $('session-label').textContent=user? `${user.nombre_completo} · ${user.rol_acceso}`:'Modo local · Fase 7R';
  $('audit-tab').classList.toggle('hidden',user?.rol_acceso!=='PROPIETARIO');
  $('users-tab').classList.toggle('hidden',user?.rol_acceso!=='PROPIETARIO');
  $('order-agreement-inline').classList.toggle('hidden',user?.rol_acceso!=='PROPIETARIO');
  if(user) $('own-login-form').elements.nombre_completo.value=user.nombre_completo;
}
function optionsFor(select, entries, label) {
  select.innerHTML='<option value="">'+esc(label)+'</option>' + entries.map(([id,text])=>`<option value="${esc(id)}">${esc(text)}</option>`).join('');
}
async function loadAll() {
  [clients,orders,catalogs]=await Promise.all([api('/api/clientes'),api('/api/pedidos'),api('/api/catalogos')]);
  renderClients();renderOrders();await Promise.all([renderPayments(),renderDashboard(),renderModel(),renderEvaluationHistory()]);
  renderHomeTasks();
  const oldProfileClient = $('profile-client').value;
  optionsFor($('profile-client'),clients.map(c=>[c.id_cliente,`ID ${c.id_cliente} · ${c.nombre_comercial}`]),'Selecciona un cliente');
  if (clients.some(c=>String(c.id_cliente)===oldProfileClient)) $('profile-client').value=oldProfileClient;
  const oldHistoryClient = $('hist-client').value;
  optionsFor($('hist-client'),clients.map(c=>[c.id_cliente, `ID ${c.id_cliente} · ${c.nombre_comercial}`]),'Selecciona un cliente');
  if (clients.some(c=>String(c.id_cliente)===oldHistoryClient)) $('hist-client').value=oldHistoryClient;
  const oldOrderClient=$('order-client').value;
  optionsFor($('order-client'),clients.filter(c=>c.estado_activo).map(c=>[c.id_cliente,`ID ${c.id_cliente} · ${c.nombre_comercial} · tarifa ${currency(c.tarifa_unitaria)} / pan · línea ${currency(c.linea_credito_max)}`]),'Selecciona un cliente activo');
  if(clients.some(c=>c.estado_activo && String(c.id_cliente)===oldOrderClient))$('order-client').value=oldOrderClient;
  updateOrderPreview();
  optionsFor($('order-route'),catalogs.vueltas.map(v=>[v.id_vuelta,`${v.nombre_vuelta} · ${v.horario_salida}`]),'Selecciona una vuelta');
  optionsFor($('payment-order'),orders.filter(o=>o.saldo_pendiente_soles>0 && o.estado_operativo!=='CANCELADO').map(o=>[o.id_pedido,`Pedido #${o.id_pedido} · cliente ID ${o.id_cliente} · saldo ${currency(o.saldo_pendiente_soles)}`]),'Selecciona un pedido');
  updatePaymentContext();
}
async function renderDashboard(){
  const d=await api('/api/dashboard/resumen');
  $('k-clientes').textContent=d.clientes;$('k-pedidos').textContent=d.pedidos;
  $('k-saldo').textContent=currency(d.saldo_pendiente_soles);$('k-morosidad').textContent=d.pedidos_vencidos;
}
function renderHomeTasks(){
  const target=$('home-tasks');
  if(!target)return;
  const registered=orders.filter(o=>o.estado_operativo==='REGISTRADO').length;
  const withBalance=orders.filter(o=>Number(o.saldo_pendiente_soles)>0 && o.estado_operativo!=='CANCELADO').length;
  const unverified=orders.filter(o=>o.estado_operativo==='SIN_VERIFICAR').length;
  const rows=[
    {label:'Pedidos registrados', detail:'Aún requieren seguimiento; registrar no significa entregar.', number:registered, tab:'pedidos'},
    {label:'Pedidos con saldo registrado', detail:'Revisar movimientos antes de cobrar.', number:withBalance, tab:'pagos'},
    {label:'Entregas antiguas sin verificar', detail:'No asumir que fueron entregadas.', number:unverified, tab:'pedidos'}
  ];
  target.innerHTML=rows.map(r=>`<button type="button" class="task-row" data-quick-tab="${r.tab}"><span><strong>${esc(r.label)}</strong><small>${esc(r.detail)}</small></span><span class="task-count">${esc(r.number)}</span></button>`).join('') +
    (currentUser?.rol_acceso==='PROPIETARIO' ? '<button type="button" class="task-row" data-quick-tab="auditoria"><span><strong>Excepciones por revisar</strong><small>Consultar advertencias comerciales sin alterar operaciones.</small></span><span aria-hidden="true">→</span></button>' : '');
}
function renderClients(){
  const q=$('client-search').value.trim().toLocaleLowerCase('es-PE');
  const state=$('client-filter-status').value;
  const displayed=clients.filter(c=>{
    if(state==='activos'&&!c.estado_activo)return false;
    if(state==='inactivos'&&c.estado_activo)return false;
    return !q || String(c.id_cliente).includes(q) || c.nombre_comercial.toLocaleLowerCase('es-PE').includes(q);
  });
  $('client-count').textContent=`${displayed.length} de ${clients.length} registrados`;
  const canManage=currentUser?.rol_acceso==='PROPIETARIO';
  $('clients-body').innerHTML=displayed.length?displayed.map(c=>{
    const canAct=canManage;
    const menu=canAct?`<details class="compact-menu"><summary>Gestionar</summary>
      <div class="compact-menu-actions">
        <button type="button" class="inline-link" data-client-edit="${c.id_cliente}">Editar</button>
        <button type="button" class="inline-link" data-client-status="${c.id_cliente}">${c.estado_activo?'Desactivar':'Reactivar'}</button>
      </div></details>`:'';
    return `<tr><td><strong>#${esc(c.id_cliente)} · ${esc(c.nombre_comercial)}</strong>${c.codigo_referencia?`<div class="counter">Referencia: ${esc(c.codigo_referencia)}</div>`:''}</td>
      <td>${esc(c.segmento_b2b)}<br><small>Tarifa ${currency(c.tarifa_unitaria)} · Línea ${currency(c.linea_credito_max)}</small></td>
      <td><span class="pill ${c.estado_activo?'pagado':'moroso'}">${c.estado_activo?'Activo':'Inactivo'}</span></td>
      <td><button type="button" class="inline-link" data-client-profile="${c.id_cliente}">Ver perfil</button> · <button type="button" class="inline-link" data-client-hist="${c.id_cliente}">Referencia</button>${menu}</td></tr>`;
  }).join(''):'<tr><td colspan="4">No hay clientes que coincidan con los filtros.</td></tr>';
}
function openClientEditor(id){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const c=clients.find(x=>String(x.id_cliente)===String(id));if(!c)return;
  $('client-status-form').classList.add('hidden');
  const f=$('client-edit-form');f.reset();
  ['id_cliente','nombre_comercial','segmento_b2b','modalidad_cobro','tarifa_unitaria','linea_credito_max','antiguedad_meses']
    .forEach(k=>{f.elements[k].value=c[k];});
  $('client-edit-title').textContent=`Editar cliente #${c.id_cliente} · ${c.nombre_comercial}`;
  f.classList.remove('hidden');f.scrollIntoView({behavior:'smooth',block:'start'});
}
function openClientStatus(id){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const c=clients.find(x=>String(x.id_cliente)===String(id));if(!c)return;
  $('client-edit-form').classList.add('hidden');
  const f=$('client-status-form');f.reset();
  f.elements.id_cliente.value=String(c.id_cliente);
  f.elements.estado_activo.value=String(!c.estado_activo);
  $('client-status-title').textContent=`${c.estado_activo?'Desactivar':'Reactivar'} cliente #${c.id_cliente} · ${c.nombre_comercial}`;
  $('client-status-help').textContent=c.estado_activo
    ?'No podrá registrar nuevos pedidos ni obtener evaluaciones nuevas. Conservará sus deudas y podrá seguir pagando pedidos previos.'
    :'Al reactivar, se permitirán nuevos pedidos. La validez de sus datos comerciales deberá revisarse.';
  $('client-status-submit').textContent=c.estado_activo?'Confirmar desactivación':'Confirmar reactivación';
  f.classList.remove('hidden');f.scrollIntoView({behavior:'smooth',block:'start'});
}
function updateOrderPreview(){
  const selected=clients.find(c=>String(c.id_cliente)===$('order-client').value);
  const panes=Number(document.querySelector('#order-form [name="cantidad_panes"]').value);
  const el=$('order-amount-preview');
  if(!selected || !Number.isInteger(panes) || panes<=0){
    el.textContent='Selecciona un cliente y una cantidad para ver el importe antes de guardar.';return;
  }
  const precio=Number(selected.tarifa_unitaria);
  const importe=precio*panes;
  const alerta=precio>Number(selected.linea_credito_max)?' ⚠️ Tarifa superior a la línea de crédito; verifica el cliente.':
    precio>5?' ⚠️ Tarifa por pan inusual; verifica antes de guardar.':'';
  el.textContent=`${panes} panes × ${currency(precio)} / pan = ${currency(importe)}. Línea de crédito: ${currency(selected.linea_credito_max)}.${alerta}`;
}
function updateClientPriceHelp(){
  const f=$('client-form');
  const tarifa=Number(f.elements.tarifa_unitaria.value);
  const linea=Number(f.elements.linea_credito_max.value);
  const el=$('client-price-help');
  if(f.elements.tarifa_unitaria.value && f.elements.linea_credito_max.value){
    el.textContent=`Tarifa por pan: ${currency(tarifa)}; línea de crédito: ${currency(linea)}.`+
      (tarifa>linea?' ⚠️ Parece que intercambiaste los valores. Revisa ambos campos.':
       tarifa>5?' ⚠️ Tarifa por pan inusual. Confirma este dato antes de guardar.':'');
  } else {el.textContent='Tarifa = precio de un pan. Línea de crédito = límite de financiamiento, no precio.';}
}
/* 8C2B: PEDIDOS COTIDIANOS */
/* 8C2B: FICHAS COMERCIALES DE PEDIDOS */
function orderFriendlyState(raw){
  const states={REGISTRADO:'Registrado',DESPACHADO:'Despacho registrado',
    CANCELADO:'Cancelado',SIN_VERIFICAR:'Sin verificar'};
  const key=String(raw??'').toUpperCase();
  return states[key]||String(raw??'Sin registrar').replaceAll('_',' ');
}
function orderFriendlyPayment(raw){
  const states={MOROSO:'Fecha vencida · revisar cobro',PAGADO:'Sin saldo pendiente',
    PENDIENTE:'Pago pendiente',PARCIAL:'Pago parcial'};
  const key=String(raw??'').toUpperCase();
  return states[key]||String(raw??'Sin registrar').replaceAll('_',' ');
}
function orderFriendlyAgreement(raw){
  const states={SIN_DECLARACION:'Sin acuerdo declarado',
    DECLARADO_INTERNAMENTE:'Declaración interna sin verificar',
    VERIFICADO:'Acuerdo verificado'};
  const key=String(raw??'').toUpperCase();
  return states[key]||String(raw??'Sin acuerdo declarado').replaceAll('_',' ');
}
function renderOrders(){
  const target=$('orders-body');
  const search=$('order-search-simple');
  const q=String(search?.value||'').trim().toLocaleLowerCase('es-PE');
  const map=new Map(clients.map(c=>[c.id_cliente,c.nombre_comercial]));
  const selected=orders.filter(o=>{
    const nombre=String(map.get(o.id_cliente)||'');
    return !q||(`#${o.id_pedido} ${o.id_pedido} ${nombre}`)
      .toLocaleLowerCase('es-PE').includes(q);
  });
  const count=$('order-visible-count');
  if(count)count.textContent=`${selected.length} de ${orders.length} pedidos`;
  const canManage=currentUser?.rol_acceso==='PROPIETARIO';
  target.innerHTML=selected.length ? selected.map(o=>{
    const agreementAction=canManage && o.estado_operativo!=='CANCELADO'
      ? `<button type="button" class="inline-link" data-order-agreement="${o.id_pedido}">Documentar acuerdo</button>` : '';
    const manage=canManage && o.estado_operativo==='REGISTRADO'
      ? `<div class="order-actions">
          <button type="button" class="inline-link" data-order-edit="${o.id_pedido}">Editar</button>
          <button type="button" class="inline-link" data-order-state="CANCELAR" data-order-id="${o.id_pedido}">Cancelar</button>
          <button type="button" class="inline-link" data-order-state="CONFIRMAR_DESPACHO" data-order-id="${o.id_pedido}">Confirmar despacho</button>
        </div>` : '';
    const cliente=map.get(o.id_cliente)||'Cliente sin nombre';
    const nota=o.estado_operativo==='REGISTRADO'
      ? 'Registrado no significa entregado.'
      : o.estado_operativo==='SIN_VERIFICAR'
        ? 'La entrega no ha sido verificada.' : '';
    return `<article class="order-card" role="listitem" aria-labelledby="order-card-title-${esc(o.id_pedido)}">
      <div class="order-card-top">
        <div><h3 id="order-card-title-${esc(o.id_pedido)}">Pedido #${esc(o.id_pedido)}</h3>
          <small>Despacho programado: ${esc(o.fecha_despacho||'Sin fecha')}</small></div>
        <span class="pill order-state">${esc(orderFriendlyState(o.estado_operativo))}</span>
      </div>
      <div class="order-card-client"><strong>${esc(cliente)}</strong>
        <span>${esc(o.cantidad_panes)} panes · Importe ${currency(o.monto_total_soles)}</span></div>
      <div class="order-card-stats">
        <div><small>Saldo registrado</small><strong>${currency(o.saldo_pendiente_soles)}</strong></div>
        <div><small>Seguimiento de cobro</small><strong>${esc(orderFriendlyPayment(o.estado_pago))}</strong></div>
      </div>
      <p class="order-card-agreement">Acuerdo: ${esc(orderFriendlyAgreement(o.acuerdo_cobro?.estado))}</p>
      ${nota?`<p class="order-card-note">${esc(nota)}</p>`:''}
      ${String(o.estado_pago).toUpperCase()==='MOROSO'?'<p class="order-card-note">El vencimiento registrado no prueba por si solo incumplimiento contractual.</p>':''}
      <div class="order-card-actions">
        <button type="button" class="outline order-view-button" data-order-detail="${o.id_pedido}">Ver pedido</button>
        ${(manage||agreementAction)?`<details class="order-more"><summary>Más opciones</summary><div class="order-more-content">${manage}${agreementAction}</div></details>`:''}
      </div>
    </article>`;
  }).join('') : `<div class="order-empty">${q?'No hay pedidos con ese número o nombre.':'Todavía no hay pedidos registrados.'}</div>`;
}
function openOrderEditor(id){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const o=orders.find(x=>String(x.id_pedido)===String(id));if(!o)return;
  if(o.estado_operativo!=='REGISTRADO')return notify('Este pedido no se puede editar.',true);
  $('order-status-form').classList.add('hidden');
  $('order-agreement-form').classList.add('hidden');
  const f=$('order-edit-form');f.reset();
  f.elements.id_pedido.value=o.id_pedido;
  optionsFor($('order-edit-route'),catalogs.vueltas.map(v=>[v.id_vuelta,v.nombre_vuelta]),'Selecciona una vuelta');
  for(const key of ['id_vuelta','fecha_despacho','fecha_vencimiento','cantidad_panes'])f.elements[key].value=o[key];
  $('order-edit-title').textContent=`Corregir pedido #${o.id_pedido} · Cliente ID ${o.id_cliente}`;
  updateOrderEditPreview();f.classList.remove('hidden');f.scrollIntoView({behavior:'smooth',block:'start'});
}
function updateOrderEditPreview(){
  const f=$('order-edit-form'); const o=orders.find(x=>String(x.id_pedido)===f.elements.id_pedido.value);
  const c=o && clients.find(x=>x.id_cliente===o.id_cliente);
  const n=Number(f.elements.cantidad_panes.value);
  $('order-edit-preview').textContent=c && Number.isInteger(n)&&n>0 ?
    `Importe anterior: ${currency(o.monto_total_soles)}. Al guardar: ${n} panes × tarifa ACTUAL ${currency(c.tarifa_unitaria)} = ${currency(n*c.tarifa_unitaria)}. Revisa antes de confirmar.` :
    'El importe se recalculará usando la tarifa actual, que podría diferir de la anterior.';
}
function openOrderAgreement(id){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const o=orders.find(x=>String(x.id_pedido)===String(id));if(!o)return;
  if(o.estado_operativo==='CANCELADO')return notify('No puede registrarse un acuerdo nuevo en un pedido cancelado.',true);
  $('order-edit-form').classList.add('hidden');
  $('order-status-form').classList.add('hidden');
  const f=$('order-agreement-form'); f.reset();
  f.elements.id_pedido.value=o.id_pedido;
  $('order-agreement-title').textContent=`Documentar acuerdo del pedido #${o.id_pedido}`;
  if(o.acuerdo_cobro?.modalidad_acordada)f.elements.modalidad_acordada.value=o.acuerdo_cobro.modalidad_acordada;
  f.classList.remove('hidden');f.scrollIntoView({behavior:'smooth',block:'start'});
}
function openOrderStatus(id,action){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const o=orders.find(x=>String(x.id_pedido)===String(id));if(!o)return;
  if(o.estado_operativo!=='REGISTRADO')return notify('Este pedido no admite cambios de estado.',true);
  $('order-edit-form').classList.add('hidden');
  $('order-agreement-form').classList.add('hidden');
  const f=$('order-status-form');f.reset();
  f.elements.id_pedido.value=id;f.elements.accion.value=action;
  const cancel=action==='CANCELAR';
  $('order-status-title').textContent=`${cancel?'Cancelar':'Confirmar despacho de'} pedido #${id}`;
  $('order-status-help').textContent=cancel?
    'Solo sin pagos ni evaluaciones. La cancelación queda auditada y el pedido permanece visible, sin crear deuda.':
    'Esta acción registra una confirmación del propietario, NO prueba la hora física de entrega. Una evaluación rechazada o pendiente la bloquea; si no hay evaluación, debes confirmar manualmente la excepción.';
  $('order-manual-label').classList.toggle('hidden',cancel);
  $('order-status-submit').textContent=cancel?'Confirmar cancelación':'Confirmar despacho';
  f.classList.remove('hidden');f.scrollIntoView({behavior:'smooth',block:'start'});
}

/* 8C2B2: DETALLE AMIGABLE */
function enhanceOrderDetail(d) {
  const body = $('order-detail-body');
  if (!body || body.querySelector('.order-friendly-overview')) return;

  const estado = String(d.estado_operativo || '').toUpperCase();
  const saldo = Number(d.saldo_pendiente_soles);

  const mensajes = {
    REGISTRADO:
      'El pedido esta registrado. Esto no confirma una entrega fisica.',
    DESPACHADO:
      'El sistema registra una confirmacion de despacho. Consulta su evidencia.',
    CANCELADO:
      'El pedido figura como cancelado. Revisa el motivo registrado.'
  };

  let siguiente =
    'Consulta la informacion disponible y las acciones permitidas.';

  if (estado === 'REGISTRADO') {
    siguiente =
      'Revisa las condiciones del pedido antes de continuar. ' +
      'La evaluacion crediticia y el despacho deben respetar las reglas vigentes.';
  }

  if (estado === 'DESPACHADO' &&
      Number.isFinite(saldo) && saldo > 0) {
    siguiente =
      'Consulta los pagos registrados y el saldo pendiente. ' +
      'Un vencimiento no demuestra por si solo incumplimiento contractual.';
  }

  if (estado === 'CANCELADO') {
    siguiente =
      'Consulta la justificacion y el historial de la cancelacion.';
  }

  const vista = document.createElement('section');
  vista.className = 'order-friendly-overview';

  const titulo = document.createElement('h3');
  titulo.textContent = 'Resumen del pedido';

  const estadoTexto = document.createElement('p');
  estadoTexto.textContent =
    mensajes[estado] ||
    'Consulta el estado registrado y verifica la informacion disponible.';

  const subtitulo = document.createElement('strong');
  subtitulo.textContent = '?Que debo hacer ahora?';

  const ayuda = document.createElement('p');
  ayuda.textContent = siguiente;

  vista.append(titulo, estadoTexto, subtitulo, ayuda);
  body.prepend(vista);

  // Conservar el acuerdo original dentro de un desplegable.
  const acuerdo = Array.from(body.children).find(
    el => el.classList.contains('reference-note')
  );

  if (acuerdo) {
    const detalles = document.createElement('details');
    detalles.className = 'order-detail-advanced';

    const resumen = document.createElement('summary');
    resumen.textContent = 'Ver acuerdo de cobro y su procedencia';

    acuerdo.replaceWith(detalles);
    detalles.append(resumen, acuerdo);
  }

  // Mantener el historial original, sin borrar sus registros.
  const historial = body.querySelector('.order-change-history');

  if (historial) {
    const encabezado = historial.previousElementSibling;
    const detalles = document.createElement('details');
    detalles.className = 'order-detail-advanced';

    const resumen = document.createElement('summary');
    resumen.textContent = 'Ver historial de cambios y decisiones';

    detalles.append(resumen);

    if (encabezado && encabezado.tagName === 'H3') {
      detalles.append(encabezado);
    }

    detalles.append(historial);
    body.append(detalles);
  }
}

async function showOrderDetail(id){
  const panel=$('order-detail-panel');panel.classList.remove('hidden');
  $('order-detail-title').textContent=`Detalle del pedido #${id}`;
  $('order-detail-body').textContent='Consultando...';
  try{
    const d=await api(`/api/pedidos/${encodeURIComponent(id)}/detalle`);
    $('order-detail-body').innerHTML=`<div class="reference-metrics">
      <div><small>Estado operativo</small><strong>${esc(d.estado_operativo)}</strong></div>
      <div><small>Saldo pendiente</small><strong>${currency(d.saldo_pendiente_soles)}</strong></div>
      <div><small>Pagos vinculados</small><strong>${esc(d.pagos_registrados)}</strong></div>
      <div><small>Evaluaciones vinculadas</small><strong>${esc(d.evaluaciones_vinculadas)}</strong></div>
    </div><p class="micro">Despacho programado: ${esc(d.fecha_despacho)} · Confirmación registrada: ${esc(d.fecha_hora_confirmacion||'No confirmada')}.</p>
    <p class="micro">Cancelación: ${esc(d.fecha_hora_cancelacion||'No cancelado')} · Motivo: ${esc(d.motivo_cancelacion||'—')}.</p>
    <div class="reference-note"><strong>Acuerdo de cobro:</strong> ${esc(d.acuerdo_cobro?.estado||'SIN_DECLARACION')}.
      Modalidad declarada: ${esc(d.acuerdo_cobro?.modalidad_acordada||'No declarada')} · Fuente: ${esc(d.acuerdo_cobro?.fuente_acuerdo||'—')}<br>
      Registrado: ${esc(d.acuerdo_cobro?.fecha_hora_registro||'—')} · ${esc(d.acuerdo_cobro?.momento_declaracion||'—')}<br>
      Referencia: ${esc(d.acuerdo_cobro?.referencia_acuerdo||'—')}<br>
      <small>${esc(d.acuerdo_cobro?.mensaje||'')}. No es constancia externa de contrato, pago ni entrega.</small></div>
    <h3>Historial de modificaciones y decisiones</h3>
    <div class="order-change-history">${d.historial_cambios.length?d.historial_cambios.map(h=>`<div class="reference-note"><strong>${esc(h.accion)}</strong> · ${esc(h.fecha_hora)} · Usuario #${esc(h.id_usuario)}<br>Motivo: ${esc(h.motivo)}<br><small>Antes: ${esc(JSON.stringify(h.antes))}<br>Después: ${esc(JSON.stringify(h.despues))}</small></div>`).join(''):'<p class="micro">Sin cambios posteriores al registro inicial.</p>'}</div>`;
    enhanceOrderDetail(d);
  }catch(e){$('order-detail-body').textContent=e.message;}
  panel.scrollIntoView({behavior:'smooth',block:'start'});
}
$('orders-body').addEventListener('click',e=>{
  const b=e.target.closest('[data-order-edit],[data-order-state],[data-order-detail],[data-order-agreement]');if(!b)return;
  if(b.dataset.orderEdit)openOrderEditor(b.dataset.orderEdit);
  else if(b.dataset.orderState)openOrderStatus(b.dataset.orderId,b.dataset.orderState);
  else if(b.dataset.orderAgreement)openOrderAgreement(b.dataset.orderAgreement);
  else if(b.dataset.orderDetail)showOrderDetail(b.dataset.orderDetail);
});
$('order-edit-form').elements.cantidad_panes.addEventListener('input',updateOrderEditPreview);
$('order-edit-cancel').addEventListener('click',()=>$('order-edit-form').classList.add('hidden'));
$('order-status-cancel').addEventListener('click',()=>$('order-status-form').classList.add('hidden'));
$('order-agreement-cancel').addEventListener('click',()=>$('order-agreement-form').classList.add('hidden'));
$('order-search-simple').addEventListener('input',renderOrders);
$('order-detail-close').addEventListener('click',()=>$('order-detail-panel').classList.add('hidden'));
$('order-edit-form').addEventListener('submit',async e=>{
  e.preventDefault();const f=e.currentTarget, id=f.elements.id_pedido.value;
  if(!window.confirm(`¿Corregir pedido #${id}? Se recalculará el monto con la tarifa actual y se registrará el motivo.`))return;
  const btn=f.querySelector('button[type="submit"]');btn.disabled=true;
  try{
    const data={id_vuelta:Number(f.elements.id_vuelta.value),fecha_despacho:f.elements.fecha_despacho.value,
      fecha_vencimiento:f.elements.fecha_vencimiento.value,cantidad_panes:Number(f.elements.cantidad_panes.value),motivo:f.elements.motivo.value};
    await api(`/api/pedidos/${encodeURIComponent(id)}`,{method:'PUT',body:JSON.stringify(data)});
    f.classList.add('hidden');await loadAll();await showOrderDetail(id);notify(`Pedido #${id} corregido y auditado.`);
  }catch(err){notify(err.message,true);}finally{btn.disabled=false;}
});
$('order-agreement-form').addEventListener('submit',async e=>{
  e.preventDefault();if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const f=e.currentTarget,id=f.elements.id_pedido.value;
  if(!window.confirm(`¿Registrar declaración de acuerdo para el pedido #${id}? Quedará fechada como documentación posterior y NO prueba un contrato.`))return;
  const btn=f.querySelector('button[type="submit"]');btn.disabled=true;
  try{
    const body={modalidad_acordada:f.elements.modalidad_acordada.value,
      fuente_acuerdo:f.elements.fuente_acuerdo.value,referencia_acuerdo:f.elements.referencia_acuerdo.value};
    await api(`/api/pedidos/${encodeURIComponent(id)}/acuerdo-cobro`,{method:'POST',body:JSON.stringify(body)});
    f.classList.add('hidden');await loadAll();await showOrderDetail(id);
    notify(`Acuerdo del pedido #${id} documentado internamente, sin alterar sus fechas ni saldos.`);
  }catch(err){notify(err.message,true);}finally{btn.disabled=false;}
});
$('order-status-form').addEventListener('submit',async e=>{
  e.preventDefault();const f=e.currentTarget,id=f.elements.id_pedido.value,accion=f.elements.accion.value;
  if(!window.confirm(`¿${accion==='CANCELAR'?'Cancelar':'Confirmar despacho del'} pedido #${id}? No se puede revertir automáticamente.`))return;
  const btn=f.querySelector('button[type="submit"]');btn.disabled=true;
  try{
    const d={accion,motivo:f.elements.motivo.value,sin_evaluacion_confirmada:f.elements.sin_evaluacion_confirmada.checked};
    await api(`/api/pedidos/${encodeURIComponent(id)}/estado`,{method:'POST',body:JSON.stringify(d)});
    f.classList.add('hidden');await loadAll();await showOrderDetail(id);notify(`Estado del Pedido #${id} actualizado y auditado.`);
  }catch(err){notify(err.message,true);}finally{btn.disabled=false;}
});

/* 8C2B4: HISTORIAL DE PAGOS EN FICHAS */
function renderPaymentCards(){
  const target=$('payments-body');
  if(!target)return;
  const search=String($('payment-search-simple')?.value||'').toLocaleLowerCase('es').trim();
  const owner=currentUser?.rol_acceso==='PROPIETARIO';
  const clientNames=new Map(clients.map(x=>[String(x.id_cliente),x.nombre_comercial]));
  const orderClients=new Map(orders.map(x=>[
    String(x.id_pedido),clientNames.get(String(x.id_cliente))||'Cliente sin nombre'
  ]));
  /* 8C2B41: BUSQUEDA EXACTA DE PAGOS */
  const pagoBuscado=search.match(/^(?:pago\s*#?\s*|#\s*)?(\d+)$/);
  const pedidoBuscado=search.match(/^(?:pedido|orden)\s*#?\s*(\d+)$/);
  const visibles=managedPayments.filter(p=>{
    // Un numero solo identifica EXCLUSIVAMENTE el ID de pago.
    // Para buscar el ID de un pedido se usa el prefijo "pedido".
    if(pagoBuscado)return String(p.id_pago)===String(Number(pagoBuscado[1]));
    if(pedidoBuscado)return String(p.id_pedido)===String(Number(pedidoBuscado[1]));
    const name=orderClients.get(String(p.id_pedido))||'';
    // Texto libre: nombre, medio, fecha y estado, sin mezclar IDs.
    const terms=[name,p.medio_pago,p.fecha_hora_pago,p.estado_registro]
      .join(' ').toLocaleLowerCase('es');
    return terms.includes(search);
  });
  $('payment-visible-count').textContent=visibles.length+' de '+managedPayments.length+' pagos';
  if(!visibles.length){
    target.innerHTML='<p class="payment-empty">'+(managedPayments.length
      ? 'No hay pagos que coincidan con tu búsqueda.'
      : 'Todavía no hay pagos registrados.')+'</p>';
    return;
  }
  target.innerHTML=visibles.map(p=>{
    const vigente=p.estado_registro==='VIGENTE';
    const name=orderClients.get(String(p.id_pedido));
    const origen=p.id_pago_origen
      ? '<p class="payment-card-origin">Vinculado al pago original #'+esc(p.id_pago_origen)+'</p>' : '';
    const motivo=!vigente && p.motivo_anulacion
      ? '<p class="payment-card-reason"><strong>Motivo registrado:</strong> '+esc(p.motivo_anulacion)+'</p>' : '';
    const acciones=owner&&vigente
      ? '<details class="payment-card-more"><summary>Más opciones para el propietario</summary>'
        +'<div class="payment-card-actions">'
        +'<button type="button" class="inline-link" data-payment-adjust="RECTIFICAR" data-payment-id="'+esc(p.id_pago)+'">Rectificar</button>'
        +'<button type="button" class="inline-link" data-payment-adjust="ANULAR" data-payment-id="'+esc(p.id_pago)+'">Anular</button>'
        +'</div></details>' : '';
    return '<article class="payment-card" aria-label="Pago #'+esc(p.id_pago)+'">'
      +'<header class="payment-card-header"><div><strong>Pago #'+esc(p.id_pago)+'</strong>'
      +'<p class="payment-card-date">'+esc(p.fecha_hora_pago)+'</p></div>'
      +'<span class="pill '+(vigente?'pagado':'moroso')+'">'+(vigente?'Vigente':'Anulado')+'</span></header>'
      +'<p class="payment-card-client">'+(name?esc(name):'Cliente no identificado en el listado')+'</p>'
      +'<p class="payment-card-order">Pedido #'+esc(p.id_pedido)+'</p>'
      +'<dl class="payment-card-facts">'
      +'<div><dt>Importe registrado</dt><dd>'+currency(p.monto_pagado_soles)+'</dd></div>'
      +'<div><dt>Medio registrado</dt><dd>'+esc(p.medio_pago)+'</dd></div>'
      +'</dl>'
      +'<p class="payment-card-note">'+(vigente
        ? 'Registro vigente para el cálculo del saldo; no acredita conciliación externa.'
        : 'Registro anulado: se conserva para auditoría y no afecta el saldo actual.')+'</p>'
      +origen+motivo+acciones+'</article>';
  }).join('');
}
async function renderPayments(){
  managedPayments=await api('/api/pagos');
  renderPaymentCards();
}
$('payment-search-simple').addEventListener('input',renderPaymentCards);

function openPaymentAdjustment(id, action){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const p=managedPayments.find(x=>String(x.id_pago)===String(id));
  if(!p||p.estado_registro!=='VIGENTE')return;
  const f=$('payment-adjust-form');
  f.reset();f.elements.id_pago.value=id;f.elements.accion.value=action;
  const replace=action==='RECTIFICAR';
  $('payment-adjust-title').textContent=`${replace?'Rectificar':'Anular'} pago #${id} del Pedido #${p.id_pedido}`;
  $('payment-adjust-info').textContent=`Pago original: ${currency(p.monto_pagado_soles)} · ${p.medio_pago} · registrado ${p.fecha_hora_pago}. La acción requiere motivo y no borra esta evidencia.`;
  $('payment-replacement-fields').classList.toggle('hidden',!replace);
  f.elements.monto_pagado_soles.required=replace;
  if(replace){f.elements.monto_pagado_soles.value=p.monto_pagado_soles;f.elements.medio_pago.value=p.medio_pago;}
  $('payment-adjust-submit').textContent=replace?'Guardar rectificación':'Confirmar anulación';
  f.classList.remove('hidden');f.scrollIntoView({behavior:'smooth',block:'start'});
}
$('payment-adjust-close').addEventListener('click',()=>$('payment-adjust-form').classList.add('hidden'));
$('payment-adjust-form').addEventListener('submit',async event=>{
  event.preventDefault();if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const f=event.currentTarget,btn=f.querySelector('[type=submit]');
  const id=f.elements.id_pago.value,action=f.elements.accion.value;
  const body={motivo:f.elements.motivo.value};
  if(action==='RECTIFICAR'){
    body.monto_pagado_soles=f.elements.monto_pagado_soles.value;
    body.medio_pago=f.elements.medio_pago.value;
  }
  btn.disabled=true;
  try{
    const result=await api(`/api/pagos/${encodeURIComponent(id)}/${action==='RECTIFICAR'?'rectificar':'anular'}`,{
      method:'POST',body:JSON.stringify(body)});
    f.classList.add('hidden');await loadAll();
    notify(`Cobranza #${id} ${action==='RECTIFICAR'?'rectificada':'anulada'}. Saldo actualizado: ${currency(result.saldo_pendiente_soles)}. No equivale a reintegro bancario.`);
  }catch(err){notify(err.message,true);}finally{btn.disabled=false;}
});
// Fase 7I: transparencia de procedencia; el frontend no calcula indicadores de ML.
const qualityOriginLabel = {
  MAESTRO_CLIENTE:'Ficha actual del cliente', PEDIDO_OLTP:'Pedido registrado',
  DERIVADO_OLTP:'Cálculo sobre OLTP', REGLA_CALENDARIO:'Regla de calendario OE1'
};
function renderQualityMatrix(items, variableKey, label){
  if(!Array.isArray(items)||!items.length)return '';
  return `<details class="reference-note"><summary><strong>${esc(label)}</strong> · ${items.length} campos (consulta de solo lectura)</summary>
    <p class="micro">Un registro operativo no prueba entrega física, cumplimiento contractual ni conciliación bancaria externa.</p>
    <div class="table-wrap"><table><thead><tr><th>Indicador</th><th>Valor</th><th>Procedencia</th><th>Limitación</th></tr></thead>
    <tbody>${items.map(row=>`<tr><td><strong>${esc(row[variableKey]||row.campo)}</strong></td>
    <td>${esc(row.valor)}</td><td>${esc(qualityOriginLabel[row.procedencia]||row.procedencia)}</td>
    <td>${esc(row.definicion_operativa||row.interpretacion)}${row.advertencias?.length?`<br><small>${row.advertencias.map(esc).join(' · ')}</small>`:''}</td></tr>`).join('')}</tbody></table></div>
    <p class="micro">Verificación externa: NO ACREDITADA para todos los campos presentados. No implica que los datos sean falsos: indica que falta evidencia independiente.</p>
  </details>`;
}
async function loadCreditProfile(){
  const id=$('profile-client').value;
  if(!id){notify('Selecciona primero un cliente.',true);return;}
  try {
    const p=await api(`/api/clientes/${encodeURIComponent(id)}/historial-crediticio`);
    const status=p.historial_suficiente_para_modelo?'Existe al menos un pedido liquidado en la aplicación.':'Sin antecedentes operativos suficientes para el modelo.';
    $('profile-info').innerHTML=`<div class="reference-metrics">
      <div><small>Exposición conservadora total</small><strong>${currency(p.saldo_pendiente_soles)}</strong></div>
      <div><small>Crédito disponible</small><strong>${currency(p.credito_disponible_soles)}</strong></div>
      <div><small>Saldo vencido</small><strong>${currency(p.saldo_vencido_soles)}</strong></div>
      <div><small>Pedidos liquidados</small><strong>${esc(p.pedidos_liquidados)}</strong></div>
      <div><small>Máximo atraso calculado</small><strong>${esc(p.dias_atraso_previos)} día(s)</strong></div>
      <div><small>Pedidos con abonos parciales (90 días)</small><strong>${esc(p.pagos_incompletos_3m)}</strong></div>
    </div><h3>Desglose por verificación de despacho</h3><div class="reference-metrics">
      <div><small>Saldo de despachos confirmados en el sistema</small><strong>${currency(p.saldo_despacho_confirmado_soles)}</strong></div>
      <div><small>Solicitudes sin despacho confirmado</small><strong>${currency(p.saldo_solicitudes_sin_despacho_soles)}</strong></div>
      <div><small>Despacho de pedidos antiguos no verificado</small><strong>${currency(p.saldo_despacho_no_verificado_soles)}</strong></div>
      <div><small>Pedidos liquidados con despacho confirmado</small><strong>${esc(p.pedidos_liquidados_con_despacho_confirmado)}</strong></div>
    </div><p class="micro"><strong>${esc(status)}</strong> ${esc(p.razon_no_evaluable||'')}</p>
    <p class="micro"><strong>Importante:</strong> ${esc(p.criterio_exposicion)}</p>
    ${p.antecedentes_despacho_verificados_para_uso_comercial?'':`<p class="reference-note"><strong>Sin antecedentes con despacho confirmado y liquidación completa.</strong> Los indicadores de mora son orientativos; no equivalen a deuda verificada por entrega física.</p>`}
    <p class="micro">Corte: ${esc(p.fecha_hora_corte)} · Pedidos futuros no incluidos: ${esc(p.pedidos_futuros_no_incluidos)}. ${esc(p.fuente)} ${esc(p.precaucion)}</p>
    ${p.calidad_indicadores?`<p class="reference-warning"><strong>Calidad de antecedentes: ${esc(p.calidad_indicadores.revision_comercial)}.</strong> ${p.calidad_indicadores.alertas.map(esc).join(' · ')}</p>
      ${renderQualityMatrix(p.calidad_indicadores.matriz,'campo','Matriz de evidencia de indicadores crediticios')}`:''}`;
    $('profile-orders-body').innerHTML=p.pedidos_evidencia.length?p.pedidos_evidencia.map(o=>`<tr>
      <td>#${esc(o.id_pedido)}</td><td>${esc(o.fecha_vencimiento)}</td>
      <td>${currency(o.monto_soles)}</td><td>${currency(o.abonado_soles)}</td>
      <td>${currency(o.saldo_pendiente_soles)}</td><td>${esc(o.estado_operativo_al_corte)}</td>
      <td>${esc(o.estado_al_corte)}</td><td>${esc(o.dias_atraso_calculados)}</td></tr>`).join(''):
      '<tr><td colspan="8">No hay pedidos operativos incluidos en este corte. El Excel histórico no se mezcla con esta tabla.</td></tr>';
  } catch(err){notify(err.message,true);}
}
// Fase 7J: revisar plausibilidad de fechas SIN corregir automáticamente ni afirmar mora contractual.
async function loadDueReview(){
  const id=$('profile-client').value;
  if(!id){notify('Selecciona primero un cliente.',true);return;}
  try {
    const d=await api(`/api/clientes/${encodeURIComponent(id)}/revision-vencimientos?limite=100`);
    const labels={
      COINCIDE_CON_HIPOTESIS:'Coincide con hipótesis (no verificado)',
      DIFIERE_DE_HIPOTESIS:'Revisar acuerdo: diferencia de hipótesis',
      SIN_REGLA_MENSUAL_CONFIRMADA:'Mensual: fecha no inferible',
      FECHAS_INCONSISTENTES:'Fechas inconsistentes',
      MODALIDAD_NO_RECONOCIDA:'Modalidad no reconocida'
    };
    $('profile-due-review-info').innerHTML=`<div class="reference-note">
      <h3>Revisión informativa de vencimientos · Fases 7J–7K</h3>
      <p><strong>Modalidad de la ficha actual:</strong> ${esc(d.modalidad_actual_cliente)}. ${esc(d.politica)}</p>
      <p>${esc(d.advertencia)}</p>
      <p class="micro">Pedidos consultados: ${esc(d.pedidos_mostrados)} de ${esc(d.pedidos_totales)}. ${d.paginacion_limitada?'La lista se limita a los 100 pedidos más recientes.':''}
      Declaraciones internas por pedido: ${esc(d.pedidos_con_declaracion_interna||0)} (ninguna validada externamente).
      Hipótesis distintas: ${esc(d.resumen_estados.DIFIERE_DE_HIPOTESIS||0)}.
      Modalidad mensual sin regla confirmada: ${esc(d.resumen_estados.SIN_REGLA_MENSUAL_CONFIRMADA||0)}.</p>
      <div class="table-wrap"><table><thead><tr><th>Pedido</th><th>Despacho programado</th><th>Vencimiento registrado</th>
        <th>Fecha orientativa</th><th>Revisión</th><th>Saldo contable</th><th>Observación</th></tr></thead>
        <tbody>${d.pedidos.length?d.pedidos.map(p=>`<tr>
          <td>#${esc(p.id_pedido)} · ${esc(p.estado_operativo)}</td>
          <td>${esc(p.fecha_despacho_programada)}</td>
          <td>${esc(p.fecha_vencimiento_registrada)}</td>
          <td>${esc(p.fecha_orientativa||'No determinable')}</td>
          <td>${esc(labels[p.estado]||p.estado)}</td>
          <td>${currency(p.saldo_contable_soles)}</td>
          <td><small>Modalidad usada: ${esc(p.modalidad_criterio_revision||p.modalidad_actual_cliente)}<br>Procedencia: ${esc(p.origen_modalidad_revision||'FICHA_ACTUAL')}<br>Acuerdo: ${esc(p.acuerdo_cobro?.estado||'SIN_DECLARACION')}</small><br>${esc(p.criterio)}${p.dias_atraso_calendario_orientativo>0?`<br><small>Retraso calendario orientativo: ${esc(p.dias_atraso_calendario_orientativo)} días; NO es mora contractual.</small>`:''}</td>
        </tr>`).join(''):'<tr><td colspan="7">No hay pedidos registrados para este cliente.</td></tr>'}</tbody></table></div>
      <p class="micro">Consulta de solo lectura. Ni los pagos vigentes ni el modelo predictivo se modifican.</p>
    </div>`;
  }catch(err){notify(err.message,true);}
}
$('profile-due-review').addEventListener('click',loadDueReview);

/* 8C2C3: EVALUACIONES GUARDADAS EN FICHAS */
async function renderEvaluationHistory(){
  const body=$('evaluations-body');
  try{
    const rows=await api('/api/evaluaciones?limite=80');
    const names=new Map(clients.map(c=>[String(c.id_cliente),c.nombre_comercial]));
    body.innerHTML=rows.length?rows.map(e=>{
      const prob=e.risk_probability===null||e.risk_probability===undefined?NaN:Number(e.risk_probability);
      const risk=Number.isFinite(prob) && prob>=0 && prob<=1
        ? (prob*100).toFixed(2)+'%':'No disponible';
      const current=e.es_vigente===true;
      const historical=e.es_vigente===false;
      const status=current?'Vigente':historical?'Histórica':'Vigencia no informada';
      const cls=current?'evaluation-current':historical?'evaluation-historic':'evaluation-unknown';
      const name=names.get(String(e.id_cliente)) || 'Cliente ID '+String(e.id_cliente??'no identificado');
      const order=e.id_pedido===null||e.id_pedido===undefined
        ? 'Sin pedido asociado':'Pedido #'+esc(e.id_pedido);
      const version=e.version_pedido?' · Versión '+esc(e.version_pedido):'';
      const rawStatus=String(e.estado_evaluacion||'No informado');
      const readable=rawStatus==='BLOQUEADA_PROPIETARIO'
        ? 'Pendiente de revisión del propietario':rawStatus.replaceAll('_',' ').toLowerCase();
      return '<article class="evaluation-card" role="listitem" aria-label="Evaluación #'+esc(e.id_evaluacion)+'">'
        +'<header class="evaluation-card-header"><div><strong>Evaluación #'+esc(e.id_evaluacion)+'</strong>'
        +'<p>'+order+version+'</p></div>'
        +'<span class="evaluation-card-state '+cls+'">'+status+'</span></header>'
        +'<p class="evaluation-card-client">'+esc(name)+'</p>'
        +'<div class="evaluation-card-risk">'
        +'<div><small>Riesgo estimado</small><strong>'+risk+'</strong></div>'
        +'<div><small>Categoría registrada</small><strong>'+esc(e.risk_category||'Sin categoría')+'</strong></div>'
        +'</div>'
        +'<p class="evaluation-card-status">Estado de evaluación: '+esc(readable)+'</p>'
        +'<p class="evaluation-card-help">'+(historical
          ? 'Versión histórica conservada para consulta; no autoriza nuevas decisiones.'
          : 'Resultado orientativo. No representa aprobación automática de crédito.')+'</p>'
        +'<button type="button" class="outline evaluation-card-view" data-show-eval="'+esc(e.id_evaluacion)+'">Ver evaluación y explicación</button>'
        +'</article>';
    }).join(''):'<p class="evaluation-card-empty">Todavía no hay evaluaciones operativas guardadas.</p>';
  }catch(err){
    body.textContent='No se pudo consultar el historial de evaluaciones: '+err.message;
  }
}

async function showSavedEvaluation(id){
  const thisRequest=++latestSavedRequest;
  const panel=$('saved-evaluation-result');
  $('reeval-panel').classList.add('hidden');
  panel.textContent=`Consultando la evaluación guardada #${id}...`;
  try{
    const e=await api(`/api/evaluaciones/${encodeURIComponent(id)}`);
    if(thisRequest!==latestSavedRequest || !currentUser)return;
    const exp=e.datos_explicacion||{};
    const factors=exp.factores_principales||[];
    showPrediction({
      ...e,top_contributing_factors:factors,
      auditoria_shap:exp.auditoria_shap||{},
      requiere_autorizacion_propietario:e.estado_evaluacion==='BLOQUEADA_PROPIETARIO'
    },'saved-evaluation-result','EVALUACIÓN GUARDADA EN OLTP');
    if(e.id_pedido!==null){
      panel.insertAdjacentHTML('beforeend',`<div class="saved-eval-actions"><p class="micro"><strong>Historial de versiones:</strong> versión ${esc(e.version_pedido||1)} de ${esc(e.total_versiones||1)} · ${e.es_vigente===false?'HISTÓRICA (no autoriza nuevas decisiones)':'VIGENTE'}${e.id_evaluacion_anterior?' · anterior #'+esc(e.id_evaluacion_anterior):''}.</p><button type="button" class="outline" data-select-eval-order="${esc(e.id_pedido)}">Seleccionar Pedido #${esc(e.id_pedido)} para otro diagnóstico</button></div>`);
    }
    if(e.es_vigente===true && e.id_pedido!==null && currentUser?.rol_acceso==='PROPIETARIO'){
      const box=document.createElement('div');
      box.className='reference-note';
      box.textContent='Verificando coherencia temporal del acuerdo...';
      panel.appendChild(box);
      try{
        const integrity=await api(`/api/evaluaciones/${encodeURIComponent(id)}/integridad-contexto`);
        if(thisRequest!==latestSavedRequest||!currentUser)return;
        box.innerHTML=`<h3>Consistencia temporal del contexto · 7N</h3>
          <p><strong>Estado:</strong> ${esc(integrity.estado)} · ${integrity.requiere_reevaluacion?'REQUIERE REVISIÓN':'SIN DIFERENCIAS DETECTADAS'}.</p>
          <p>${esc(integrity.advertencia)}</p>
          ${integrity.campos_modificados?.length?`<p class="micro">Cambios de evidencia: ${esc(integrity.campos_modificados.join(', '))}</p>`:''}
          ${integrity.variables_modificadas?.length?`<p class="micro">Variables distintas: ${esc(integrity.variables_modificadas.join(', '))}</p>`:''}
          <p class="micro">Consulta informativa sin escritura; una declaración administrativa no equivale a un contrato externo.</p>`;
      }catch(err){if(thisRequest===latestSavedRequest)box.textContent='No se pudo comprobar la procedencia actual: '+err.message;}
      $('reeval-eval-id').value=e.id_evaluacion;
      $('reeval-reason').value='';
      $('reeval-panel').classList.remove('hidden');
    }
    panel.scrollIntoView({behavior:'smooth',block:'center'});
  }catch(err){if(thisRequest===latestSavedRequest)panel.textContent=`No se pudo abrir la evaluación guardada: ${err.message}`;}
}
$('reeval-form').addEventListener('submit',async event=>{
  event.preventDefault();
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const id=Number($('reeval-eval-id').value);
  const motivo=$('reeval-reason').value.trim();
  if(motivo.length<10){notify('Indica el motivo de la reevaluación.',true);return;}
  if(!window.confirm(`¿Crear una nueva versión a partir de la evaluación #${id}? Las anteriores permanecen guardadas.`))return;
  const button=event.currentTarget.querySelector('button[type="submit"]');
  button.disabled=true;
  try{
    const r=await api(`/api/evaluaciones/${encodeURIComponent(id)}/reevaluar`,{
      method:'POST',body:JSON.stringify({motivo})});
    await renderEvaluationHistory();
    await showSavedEvaluation(r.id_evaluacion);
    notify(`Reevaluación #${r.id_evaluacion} (versión ${r.version_pedido}) guardada. Revisa la decisión vigente.`);
  }catch(err){notify(err.message,true);}
  finally{button.disabled=false;}
});
$('profile-consult').addEventListener('click',loadCreditProfile);

async function showEnvironment(){
  try {
    const info=await api('/api/health');
    const banner=$('environment-banner');
    banner.classList.toggle('hidden',!info.entorno_sintetico);
    banner.textContent=info.entorno_sintetico
      ? 'Modo de prueba: estás utilizando datos sintéticos. Estos registros no representan operaciones reales ni deben usarse para conceder crédito.'
      : '';
  }catch(error){
    // No afirmar que es una demo sin recibir confirmación del servidor.
    $('environment-banner').classList.add('hidden');
  }
}
function setPredContext(id, blocked=false){
  const order=orders.find(o=>String(o.id_pedido)===String(id));
  const label=$('pred-context');
  label.classList.toggle('is-blocked',blocked);
  label.textContent=order
    ? `DIAGNÓSTICO DEL PEDIDO #${order.id_pedido} · cliente ID ${order.id_cliente} · despacho ${order.fecha_despacho}. `+
      (blocked?'Bloqueado para una predicción nueva. ':'')+
      'No afecta ni anula las evaluaciones guardadas de otros pedidos.'
    : 'Selecciona un pedido. Su diagnóstico es independiente de las evaluaciones ya guardadas.';
}
async function renderModel(){
  const data=await api('/api/modelo/estado');
  const modelReady=data.artefactos_presentes===true && data.entorno_compatible===true;
  $('model-state').innerHTML=`<strong>${modelReady?'El sistema está preparado para evaluar pedidos.':'La evaluación no está disponible en este momento.'}</strong>
    <details class="advanced-disclosure"><summary>Ver información técnica del motor</summary><p>Artefactos: ${data.artefactos_presentes?'presentes':'faltantes'} · scikit-learn instalado: ${esc(data.scikit_learn_instalado)} · requerido: ${esc(data.scikit_learn_requerido)}.</p><p>${esc(data.mensaje)}</p></details>`;
  const selected = $('pred-order').value;
  optionsFor($('pred-order'),orders.map(o=>[o.id_pedido,`Pedido #${o.id_pedido} · cliente ${o.id_cliente} · ${o.fecha_despacho}`]),'Elige un pedido');
  if (orders.some(o=>String(o.id_pedido)===selected)) $('pred-order').value=selected;
  eligibleOrderId=null;
  $('pred-submit').disabled=true;
  setPredContext($('pred-order').value);
}
function showDiagnostics(report) {
  const summary = report.resumen_credito;
  const eligible = report.evaluable === true;
  eligibleOrderId = eligible ? String(report.id_pedido) : null;
  $('pred-submit').disabled = !eligible;
  setPredContext(report.id_pedido,!eligible);
  let html = `<h3>Diagnóstico actual del Pedido #${esc(report.id_pedido)} · ${eligible?'elegible para una predicción nueva':'bloqueado para una predicción nueva'}</h3>
    <p class="micro">Corte: ${esc(report.fecha_corte)}. Esta consulta no modifica pedidos, pagos ni evaluaciones guardadas. No debe confundirse con una predicción previamente persistida.</p>`;
  if(summary){
    html += `<div class="reference-metrics">
      <div><small>Crédito disponible</small><strong>${currency(summary.credito_disponible_soles)}</strong></div>
      <div><small>Importe del pedido</small><strong>${currency(summary.importe_pedido_soles)}</strong></div>
      <div><small>Saldo proyectado</small><strong>${currency(summary.saldo_proyectado_soles)}</strong></div>
      <div><small>Pedidos liquidados anteriores</small><strong>${esc(summary.pedidos_liquidados)}</strong></div>
    </div>`;
  }
  if(report.contexto_modalidad_cobro){
    const m=report.contexto_modalidad_cobro;
    html+=`<div class="reference-warning"><strong>Modalidad de cobro utilizada para la predicción:</strong>
      ${esc(m.modalidad_cobro_usada)} · Origen: ${esc(m.origen)} · Estado del acuerdo: ${esc(m.estado_acuerdo)}.
      <p class="micro">${esc(m.advertencia)}${m.fecha_hora_declaracion ? ' Registro: '+esc(m.fecha_hora_declaracion)+'.' : ''}
      No acreditada externamente.</p></div>`;
  }
  if(report.bloqueos.length) html+=`<div class="reference-warning credit-block-explanation"><strong>¿Por qué no se puede continuar?</strong><p>Este pedido no cumple todas las condiciones para una evaluación nueva. Revisa los motivos registrados a continuación. No se modifica ninguna evaluación anterior.</p><ul>${report.bloqueos.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`;
  if(report.advertencias.length) html+=`<p class="micro"><strong>Precauciones:</strong> ${report.advertencias.map(esc).join(' · ')}</p>`;
  if(eligible && report.variables_crudas){
    html+=`<details class="advanced-disclosure"><summary>Ver las 15 variables y la preparación técnica</summary><div class="feature-grid">${Object.entries(report.variables_crudas).map(([k,v])=>`<div><small>${esc(k)}</small><strong>${esc(v)}</strong></div>`).join('')}</div><p class="micro">${esc(report.trazabilidad.advertencia)} · ${esc(report.trazabilidad.operaciones_previas)} pedidos previos con despacho anterior.</p></details>`;
  }
  if(report.calidad_datos?.variables){
    const q=report.calidad_datos.variables;
    html+=`<p class="reference-warning"><strong>Uso comercial pendiente de validación:</strong> ${esc(q.motivo_revision)}</p>`+
      `<details class="advanced-disclosure"><summary>Ver procedencia de variables</summary>${renderQualityMatrix(q.matriz,'variable','Procedencia de las 15 variables del modelo')}</details>`;
  }else if(report.calidad_datos?.perfil){
    html+=`<p class="micro"><strong>Calidad del perfil:</strong> ${esc(report.calidad_datos.perfil.revision_comercial)}</p>`;
  }
  $('pred-input-info').innerHTML=html;
}
let ownerReviewState = null;
let decisionSubmitting = false;
/* 8C2C4: ORIENTACION DE DECISIONES CREDITICIAS */
function renderOwnerDecisionHelp(review, blocks){
  const target=$('auth-review-help');
  if(!target)return;
  const mensajes=[];
  if(review?.puede_autorizar===true){
    mensajes.push('La autorización excepcional está disponible según la revisión actual; no confirma despacho físico.');
  }else{
    mensajes.push('La autorización excepcional no está disponible en esta revisión.');
  }
  if(review?.puede_rechazar===true){
    mensajes.push('El rechazo puede registrarse únicamente con un motivo verificable.');
  }else{
    mensajes.push('No se pueden registrar decisiones nuevas sobre esta evaluación.');
  }
  if(Array.isArray(blocks)&&blocks.length){
    mensajes.push('Consulta arriba los motivos que impiden continuar.');
  }
  mensajes.push('Todas las decisiones quedan registradas para auditoría.');
  target.textContent=mensajes.join(' ');
}
function updateOwnerSubmit(){
  const choice=$('auth-decision').value;
  const allowed=!!ownerReviewState && (
    choice==='RECHAZAR' ? ownerReviewState.puede_rechazar : ownerReviewState.puede_autorizar
  );
  $('auth-submit').disabled=decisionSubmitting || !allowed;
}
async function loadOwnerReview(id){
  ownerReviewState=null;
  $('auth-submit').disabled=true;
  const label=$('auth-review-message');
  label.textContent='Comprobando el estado actual del pedido y el crédito disponible...';
  const help=$('auth-review-help');
  if(help)help.textContent='Comprobando condiciones actuales antes de habilitar una decisión.';
  try{
    const [review,audit]=await Promise.all([
      api(`/api/evaluaciones/${encodeURIComponent(id)}/revision`),
      api(`/api/evaluaciones/${encodeURIComponent(id)}/auditoria`)
    ]);
    if(String($('auth-eval-id').value)!==String(id))return;
    ownerReviewState=review;
    const blocks=review.bloqueos||[];
    label.textContent=review.mensaje+(blocks.length?' Motivos: '+blocks.join(' · '):'');
    renderOwnerDecisionHelp(review,blocks);
    $('authorization-form').classList.toggle('hidden',!review.puede_rechazar);
    $('decision-audit-panel').classList.remove('hidden');
    $('decision-audit-list').innerHTML=audit.decisiones.length
      ? audit.decisiones.map(d=>`<div class="audit-entry"><strong>${esc(d.decision)}</strong> · ${esc(d.fecha_hora)} · ${esc(d.usuario)}<p>${esc(d.justificacion)}</p></div>`).join('')
      : '<p class="micro">Sin decisiones humanas registradas todavía.</p>';
    updateOwnerSubmit();
  }catch(err){
    $('auth-submit').disabled=true;
    label.textContent='No se pudo comprobar la revisión: '+err.message;
    const help=$('auth-review-help');
    if(help)help.textContent='No se puede continuar sin una revisión válida. Verifica la conexión y consulta el historial antes de reintentar.';
  }
}
$('auth-decision').addEventListener('change',updateOwnerSubmit);
function isCategoricalIndicator(feature){
  return ['estacion_anio_','segmento_b2b_','vuelta_reparto_','modalidad_cobro_']
    .some(prefix=>String(feature||'').startsWith(prefix));
}
function renderShapFactor(f,maximum){
  const n=Number(f.shap_contribution);
  const width=Math.min(100,Math.round(Math.abs(n)/maximum*100));
  const isIndicator=f.es_indicador===true || isCategoricalIndicator(f.feature);
  const numericValue=Number(f.valor_transformado??f.valor_entrada);
  const indicatorLabel=isIndicator
    ? ` · indicador ${numericValue===0?'inactivo (0)':numericValue===1?'activo (1)':'transformado'}`:'';
  const source=isIndicator && f.variable_origen!==undefined
    ? ` <span class="factor-description">Variable original: ${esc(f.variable_origen)} = ${esc(f.valor_entrada)}.</span>`:'';
  return `<div class="factor"><div><b>${esc(f.etiqueta||f.feature)}${esc(indicatorLabel)}</b><small>${n>=0?'+':''}${n.toFixed(5)} · ${n>=0?'aumenta':'reduce'} la salida relativa a la base SHAP</small></div>${source}<div class="factor-track"><div class="factor-fill ${n>=0?'factor-up':'factor-down'}" style="width:${width}%"></div></div></div>`;
}
function showPrediction(result,containerId='pred-result',originLabel='PREDICCIÓN NUEVA DEL PEDIDO SELECCIONADO'){
  const pct=(Number(result.risk_probability)*100).toFixed(2);
  const factors=result.top_contributing_factors||[];
  const maximum=Math.max(...factors.map(x=>Math.abs(Number(x.shap_contribution))),0.000001);
  const orderLabel=result.id_pedido===null || result.id_pedido===undefined
    ? 'Pedido no identificado':'Pedido #'+esc(result.id_pedido);
  const error=result.auditoria_shap?.error_aditividad;
  const errorText=Number.isFinite(Number(error)) && error!==undefined
    ? Number(error).toFixed(8):'No disponible';
  const timeValue=Number(result.latencia_ms);
  const timeText=(result.latencia_ms===undefined || result.latencia_ms===null || !Number.isFinite(timeValue))
    ? 'No registrado'
    : `${result.latencia_aproximada?'≈ ':''}${esc(timeValue.toFixed(1))} ms${result.latencia_aproximada?' (recuperado de auditoría, redondeado)':''}`;
  $(containerId).innerHTML=`<div class="pred-origin">${esc(originLabel)}</div>
    <h3>Evaluación #${esc(result.id_evaluacion)} · ${orderLabel}</h3>
    <p class="pred-order-id">Cliente ID ${esc(result.id_cliente??'No identificado')} · Estado: ${esc(result.estado_evaluacion)}.</p>
    <div class="risk-main"><strong>${pct}%</strong><span class="pill ${esc(result.risk_category==='Alto'?'moroso':result.risk_category==='Medio'?'parcial':'pagado')}">Riesgo ${esc(result.risk_category)}</span></div>
    <div class="human-decision-note"><strong>Esta evaluación no es una autorización.</strong><p>El propietario debe revisar las condiciones y decidir según las reglas comerciales.</p></div>
    ${window.LLShapSimple ? window.LLShapSimple.render(result) : '<p class="reference-warning">No se pudo cargar la explicación resumida. Revisa el detalle técnico.</p>'}
    <details class="credit-technical"><summary>Ver explicación técnica completa (23 aportes SHAP)</summary>
      <div class="credit-technical-inner"><h3>Cinco aportes principales</h3>
      ${factors.map(f=>renderShapFactor(f,maximum)).join('')}
      <p class="micro">15 variables originales → 23 columnas transformadas (incluye indicadores binarios). Un indicador inactivo también puede tener aporte SHAP. No implica efecto causal.</p>
      <p class="micro">Aditividad SHAP: ${errorText}. Tiempo de inferencia + SHAP: ${timeText}. Resultado orientativo; no autoriza despacho ni acredita pagos.</p>
      ${window.LLWaterfall ? window.LLWaterfall.render(result) : '<p class="reference-warning">Waterfall no disponible: falta cargar el módulo local de visualización.</p>'}
      </div>
    </details>`;
  const highOwner=result.risk_category==='Alto' && currentUser?.rol_acceso==='PROPIETARIO';
  ownerReviewState=null;
  $('authorization-form').classList.toggle('hidden',!highOwner);
  $('decision-audit-panel').classList.toggle('hidden',!highOwner);
  $('auth-eval-id').value=result.id_evaluacion;
  $('auth-reason').value='';
  $('auth-submit').disabled=true;
  if(highOwner)loadOwnerReview(result.id_evaluacion);
}
$('pred-order').addEventListener('change',()=>{
  setPredContext($('pred-order').value);
  eligibleOrderId=null;
  $('pred-submit').disabled=true;
  $('pred-input-info').textContent='Revisa la elegibilidad y las 15 variables antes de predecir.';
  $('pred-result').textContent='';
  $('authorization-form').classList.add('hidden');
  $('decision-audit-panel').classList.add('hidden');
});
$('pred-preview').addEventListener('click',async()=>{
  const id=$('pred-order').value;if(!id){notify('Elige primero un pedido.',true);return;}
  eligibleOrderId=null;
  $('pred-submit').disabled=true;
  $('pred-input-info').textContent=`Comprobando el Pedido #${id}...`;
  try{
    const report=await api(`/api/evaluaciones/diagnostico/${encodeURIComponent(id)}`);
    if(String($('pred-order').value)!==String(id))return;
    showDiagnostics(report);
    // Un diagnóstico bloqueado es un estado esperado, no un error global del sistema.
    // Sus motivos ya son visibles en el panel del pedido seleccionado.
  } catch(err){$('pred-input-info').textContent='';notify(err.message,true);}
});
$('pred-submit').addEventListener('click',async()=>{
  const id=Number($('pred-order').value);if(!id){notify('Elige primero un pedido.',true);return;}
  if(eligibleOrderId!==String(id)){notify('Primero revisa el diagnóstico del pedido actual.',true);return;}
  const btn=$('pred-submit');btn.disabled=true;btn.textContent='Ejecutando modelo y SHAP...';
  try{const r=await api('/api/evaluaciones/predecir',{method:'POST',body:JSON.stringify({id_pedido:id})});
    await renderEvaluationHistory();
    if(String($('pred-order').value)===String(id))showPrediction(r);
    notify(`Evaluación #${r.id_evaluacion} guardada para el Pedido #${r.id_pedido}. Abre el historial si cambiaste de pedido.`);}
  catch(err){notify(err.message,true);}finally{eligibleOrderId=null;btn.disabled=true;btn.textContent='Evaluar pedido';}
});
$('authorization-form').addEventListener('submit',async e=>{
  e.preventDefault();
  if(decisionSubmitting || currentUser?.rol_acceso!=='PROPIETARIO')return;
  const id=$('auth-eval-id').value;
  const decision=$('auth-decision').value;
  const justificacion=$('auth-reason').value;
  if(!ownerReviewState || $('auth-submit').disabled)return;
  if(!window.confirm(`¿Registrar ${decision} para la evaluación #${id}? La decisión quedará auditada.`))return;
  decisionSubmitting=true;updateOwnerSubmit();
  try{
    const r=await api(`/api/evaluaciones/${encodeURIComponent(id)}/autorizar`,{
      method:'POST',body:JSON.stringify({decision,justificacion})});
    await renderEvaluationHistory();await showSavedEvaluation(id);
    notify(`Decisión registrada: ${r.estado_evaluacion}`);
  }catch(err){notify(err.message,true);}
  finally{decisionSubmitting=false;updateOwnerSubmit();}
});
async function formTask(form,event,url,body,success){
  event.preventDefault();const button=form.querySelector('button[type=submit],button.primary');
  button.disabled=true;
  try {await api(url,{method:'POST',body:JSON.stringify(body)});form.reset();await loadAll();notify(success);}
  catch(err){notify(err.message,true);}finally{button.disabled=false;}
}
$('login-form').addEventListener('submit',async e=>{
  e.preventDefault();const f=e.currentTarget;const button=f.querySelector('button');button.disabled=true;
  try {const user=await api('/api/auth/login',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(f)))});csrf=user.csrf_token;setSession(user);await showEnvironment();await loadAll();if(user.rol_acceso==='PROPIETARIO')await loadAuditActions();$('notice').classList.add('hidden');}
  catch(err){notify(err.message,true);}finally{button.disabled=false;}
});
$('logout').addEventListener('click',async()=>{
  try{await api('/api/auth/logout',{method:'POST'});location.reload();}catch(err){notify(err.message,true);}
});
$('order-client').addEventListener('change',updateOrderPreview);
document.querySelector('#order-form [name="cantidad_panes"]').addEventListener('input',updateOrderPreview);
document.querySelector('#client-form [name="tarifa_unitaria"]').addEventListener('input',updateClientPriceHelp);
document.querySelector('#client-form [name="linea_credito_max"]').addEventListener('input',updateClientPriceHelp);
$('client-form').addEventListener('submit',e=>formTask(e.currentTarget,e,'/api/clientes',Object.fromEntries(new FormData(e.currentTarget)),'Cliente registrado correctamente.'));
$('client-search').addEventListener('input',renderClients);
$('client-filter-status').addEventListener('change',renderClients);
$('client-edit-cancel').addEventListener('click',()=>$('client-edit-form').classList.add('hidden'));
$('client-status-cancel').addEventListener('click',()=>$('client-status-form').classList.add('hidden'));
$('client-edit-form').addEventListener('submit',async event=>{
  event.preventDefault();if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const f=event.currentTarget,btn=f.querySelector('[type=submit]'),id=f.elements.id_cliente.value;
  const body=Object.fromEntries(new FormData(f));delete body.id_cliente;
  btn.disabled=true;
  try{await api(`/api/clientes/${encodeURIComponent(id)}`,{method:'PUT',body:JSON.stringify(body)});
    f.classList.add('hidden');await loadAll();notify(`Cliente #${id} actualizado. Los pedidos anteriores no se han recalculado.`);
  }catch(err){notify(err.message,true);}finally{btn.disabled=false;}
});
$('client-status-form').addEventListener('submit',async event=>{
  event.preventDefault();if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const f=event.currentTarget,btn=f.querySelector('[type=submit]'),id=f.elements.id_cliente.value;
  btn.disabled=true;
  try{const result=await api(`/api/clientes/${encodeURIComponent(id)}/estado`,{
    method:'PATCH',body:JSON.stringify({estado_activo:f.elements.estado_activo.value==='true',motivo:f.elements.motivo.value})});
    f.classList.add('hidden');await loadAll();notify(result.mensaje);
  }catch(err){notify(err.message,true);}finally{btn.disabled=false;}
});
$('order-form').addEventListener('submit',e=>{
  const body=Object.fromEntries(new FormData(e.currentTarget));
  if(!body.modalidad_acordada){
    delete body.modalidad_acordada; delete body.fuente_acuerdo; delete body.referencia_acuerdo;
  }
  return formTask(e.currentTarget,e,'/api/pedidos',body,'Pedido registrado correctamente.');
});
// Fase 7Q: doble verificación antes de registrar dinero en la base OLTP.

/* 8C2B3: CONTEXTO AMIGABLE DE COBROS */
function updatePaymentContext(){
  const panel=$('payment-context');
  const selector=$('payment-order');
  const campo=$('payment-form').querySelector('[name="monto_pagado_soles"]');
  if(!panel||!selector||!campo)return;
  const pedido=orders.find(p=>String(p.id_pedido)===String(selector.value));
  panel.replaceChildren();
  panel.classList.remove('payment-context-warning');
  if(!pedido){
    panel.textContent='Selecciona un pedido para consultar el cliente y el saldo registrado.';
    return;
  }
  const cliente=clients.find(c=>String(c.id_cliente)===String(pedido.id_cliente));
  const saldo=Number(pedido.saldo_pendiente_soles);
  const titulo=document.createElement('strong');
  titulo.textContent='Pedido #'+pedido.id_pedido+' · '+(cliente?.nombre_comercial||'Cliente ID '+pedido.id_cliente);
  const fila=document.createElement('div');
  fila.className='payment-context-balance';
  const etiqueta=document.createElement('span');
  etiqueta.textContent='Saldo registrado para este pedido';
  const importe=document.createElement('strong');
  importe.textContent=Number.isFinite(saldo)?currency(saldo):'No disponible';
  fila.append(etiqueta,importe);
  const ayuda=document.createElement('p');
  ayuda.className='payment-context-help';
  const ingresado=String(campo.value||'').trim();
  if(!Number.isFinite(saldo)||saldo<=0||pedido.estado_operativo==='CANCELADO'){
    panel.classList.add('payment-context-warning');
    ayuda.textContent='Este pedido no reúne las condiciones visibles para registrar otro pago. Actualiza los datos.';
  }else if(!ingresado){
    ayuda.textContent='Introduce el dinero recibido. También puedes registrar un pago parcial.';
  }else{
    const monto=Number(ingresado);
    if(!Number.isFinite(monto)||monto<=0){
      panel.classList.add('payment-context-warning');
      ayuda.textContent='El importe debe ser mayor que cero.';
    }else if(monto>saldo+0.000001){
      panel.classList.add('payment-context-warning');
      ayuda.textContent='El importe supera el saldo pendiente. Revisa la cantidad antes de continuar.';
    }else{
      const restante=Math.max(0,Math.round((saldo-monto)*100)/100);
      ayuda.textContent='Si se confirma el pago, el saldo estimado sería '+currency(restante)+
        '. El saldo definitivo lo valida y calcula el servidor.';
    }
  }
  panel.append(titulo,fila,ayuda);
}
$('payment-order').addEventListener('change',updatePaymentContext);
$('payment-form').querySelector('[name="monto_pagado_soles"]')
  .addEventListener('input',updatePaymentContext);

$('payment-form').addEventListener('submit',e=>{
  e.preventDefault();
  const form=e.currentTarget;
  const submit=form.querySelector('button[type="submit"]');
  if(submit?.disabled)return;
  const body=Object.fromEntries(new FormData(form));
  const order=orders.find(o=>String(o.id_pedido)===String(body.id_pedido));
  const amount=Number(body.monto_pagado_soles);
  if(!order || order.estado_operativo==='CANCELADO'){
    notify('Selecciona un pedido válido. Actualiza los datos si el pedido cambió.',true);return;
  }
  if(!Number.isFinite(amount) || amount<=0 || amount>Number(order.saldo_pendiente_soles)+0.000001){
    notify('El importe debe ser positivo y no superar el saldo pendiente mostrado. Actualiza los datos antes de registrar.',true);return;
  }
  const label=`Pedido #${order.id_pedido} · ${currency(amount)} · ${body.medio_pago} · saldo mostrado ${currency(order.saldo_pendiente_soles)}`;
  if(!window.confirm(`¿Confirmar la cobranza?\n${label}\nEl registro quedará auditado; los errores se corrigen por anulación o rectificación.`))return;
  return formTask(form,e,'/api/pagos',body,'Cobranza registrada correctamente. Comprueba su asiento en el historial.');
});
$('refresh').addEventListener('click',async()=>{try{await loadAll();notify('Datos actualizados.');}catch(err){notify(err.message,true);}});

document.addEventListener('click',event=>{
  const paymentAdjustButton=event.target.closest('button[data-payment-adjust]');
  if(paymentAdjustButton)openPaymentAdjustment(paymentAdjustButton.dataset.paymentId,paymentAdjustButton.dataset.paymentAdjust);
  const editClientButton=event.target.closest('button[data-client-edit]');
  if(editClientButton)openClientEditor(editClientButton.dataset.clientEdit);
  const statusClientButton=event.target.closest('button[data-client-status]');
  if(statusClientButton)openClientStatus(statusClientButton.dataset.clientStatus);
  const profileButton=event.target.closest('button[data-client-profile]');
  if(profileButton){
    document.querySelector('button[data-tab="perfil"]').click();
    $('profile-client').value=profileButton.dataset.clientProfile;
    loadCreditProfile();
  }
  const evalButton=event.target.closest('button[data-show-eval]');
  if(evalButton) showSavedEvaluation(evalButton.dataset.showEval);
  const selectSaved=event.target.closest('button[data-select-eval-order]');
  if(selectSaved){
    const id=selectSaved.dataset.selectEvalOrder;
    if(orders.some(o=>String(o.id_pedido)===String(id))){
      $('pred-order').value=id;
      $('pred-order').dispatchEvent(new Event('change'));
      $('pred-order').scrollIntoView({behavior:'smooth',block:'center'});
    }
  }
});

/* Fase 3C: consultas de datos históricos, siempre separadas del OLTP. */
async function refStatus(){
  try{
    const x=await api('/api/historial-referencia/estado');
    $('hist-status').textContent=x.disponible
      ? `Historial de referencia disponible: ${x.operaciones} operaciones de ${x.clientes_con_historial} clientes (${x.fecha_inicio} a ${x.fecha_fin}). No incluye pagos individuales.`
      : `Historial no disponible: ${x.advertencia}`;
    $('hist-status').classList.toggle('reference-unavailable',!x.disponible);
    return x.disponible;
  }catch(err){ $('hist-status').textContent=`No se pudo consultar el historial: ${err.message}`;return false; }
}
async function loadHistory(){
  const id=$('hist-client').value;
  if(!id){notify('Selecciona primero un cliente.',true);return;}
  historical.selectedCode=null;
  $('hist-detail-panel').classList.add('hidden');$('hist-result').innerHTML='';
  try{
    const [history,operations]=await Promise.all([
      api(`/api/historial-referencia/clientes/${encodeURIComponent(id)}?limite=${historical.limit}&desplazamiento=${historical.offset}`),
      api(`/api/clientes/${encodeURIComponent(id)}/historial-crediticio`)
    ]);
    historical.total=history.total;
    $('hist-count').textContent=`${history.total} operaciones históricas`;
    $('hist-operational').textContent=`BASE OPERATIVA (independiente): ${operations.pedidos_registrados} pedido(s) de la aplicación · saldo actual registrado ${currency(operations.saldo_pendiente_soles)}. Esta cifra NO proviene del historial Excel.`;
    $('hist-summary').innerHTML=`<div class="reference-metrics"><div><small>Período del cliente</small><strong>${esc(history.fecha_inicio||'Sin referencia')} — ${esc(history.fecha_fin||'—')}</strong></div><div><small>Operaciones históricas</small><strong>${history.total}</strong></div><div><small>Campos incompletos en sus registros</small><strong>${Object.values(history.faltantes||{}).reduce((a,b)=>a+Number(b||0),0)} ocurrencias</strong></div></div><p class="micro">${esc(history.advertencia)}</p>`;
    $('hist-body').innerHTML=history.operaciones.length?history.operaciones.map(o=>`<tr><td>${esc(o.fecha_evaluacion)}</td><td>${esc(o.codigo_registro)}</td><td>${o.cantidad_panes_ciclo===null?'Sin dato':esc(o.cantidad_panes_ciclo)}</td><td>${o.tarifa_unitaria_soles===null?'—':currency(o.tarifa_unitaria_soles)}</td><td>${o.saldo_pendiente_previo_soles===null?'Sin dato':currency(o.saldo_pendiente_previo_soles)}</td><td>${o.dias_atraso_previos===null?'Sin dato':esc(o.dias_atraso_previos)}</td><td>${esc(o.vuelta_historica_normalizada)}</td><td><button type="button" class="inline-link" data-history-operation="${esc(o.codigo_registro)}">Revisar</button></td></tr>`).join(''):'<tr><td colspan="8">Este cliente no tiene operaciones en el historial de referencia.</td></tr>';
    $('hist-page').textContent=history.total?`Registros ${historical.offset+1}–${Math.min(historical.offset+historical.limit,history.total)} de ${history.total}`:'Sin operaciones';
    $('hist-prev').disabled=historical.offset===0;
    $('hist-next').disabled=historical.offset+historical.limit>=history.total;
  }catch(err){notify(err.message,true);}
}
async function openHistoricalOperation(code){
  historical.selectedCode=code;
  $('hist-result').innerHTML='';$('hist-explain').disabled=true;
  try{
    const p=await api(`/api/historial-referencia/operaciones/${encodeURIComponent(code)}/preparar`);
    $('hist-detail-panel').classList.remove('hidden');
    $('hist-detail-title').textContent=`Operación ${p.codigo_registro} · ${p.cliente} · ${p.fecha_operacion_historica}`;
    if(!p.preparado){
      $('hist-input-info').innerHTML=`<p class="reference-error"><strong>No se puede evaluar este registro:</strong> ${p.campos_con_problemas.map(esc).join(', ')}. No se reemplazarán datos faltantes por valores inventados.</p>`;
    }else{
      $('hist-input-info').innerHTML=`<h3>15 variables históricas / derivadas</h3><div class="feature-grid">${Object.entries(p.variables_crudas).map(([k,v])=>`<div><small>${esc(k)}</small><strong>${esc(v)}</strong></div>`).join('')}</div><p class="micro">${esc(p.fuentes.observadas)} ${esc(p.fuentes.calculadas)} ${p.nota_ruta?esc(p.nota_ruta):''}</p>`;
      if(p.calidad_historica){
        $('hist-input-info').innerHTML+=`<p class="reference-warning"><strong>Referencia no conciliada:</strong> ${esc(p.calidad_historica.advertencia)}</p>`+
          renderQualityMatrix(p.calidad_historica.matriz,'variable','Procedencia del registro histórico (15 campos)');
      }
      $('hist-explain').disabled=currentUser?.rol_acceso!=='PROPIETARIO';
      if(currentUser?.rol_acceso!=='PROPIETARIO') $('hist-input-info').innerHTML+='<p class="micro">Solo el propietario puede ejecutar explicaciones retrospectivas.</p>';
    }
    $('hist-detail-panel').scrollIntoView({behavior:'smooth',block:'start'});
  }catch(err){historical.selectedCode=null;notify(err.message,true);}
}
async function explainHistoricalOperation(){
  if(!historical.selectedCode)return;
  const button=$('hist-explain'); button.disabled=true; button.textContent='Calculando SHAP...';
  try{
    const data=await api(`/api/historial-referencia/operaciones/${encodeURIComponent(historical.selectedCode)}/explicar`,{method:'POST'});
    const r=data.resultado_modelo; const factors=r.top_contributing_factors||[];
    const max=Math.max(...factors.map(x=>Math.abs(Number(x.shap_contribution))),0.000001);
    $('hist-result').innerHTML=`<div class="reference-warning"><strong>REPRODUCCIÓN RETROSPECTIVA · NO ES UNA DECISIÓN DE CRÉDITO</strong><p>${esc(data.advertencia)}</p></div><h3>${esc(data.codigo_registro)} · Modelo Stacking real</h3><div class="risk-main"><strong>${(Number(r.risk_probability)*100).toFixed(2)}%</strong><span class="pill">Categoría técnica: ${esc(r.risk_category)}</span></div><h3>Factores SHAP</h3>${factors.map(f=>{const n=Number(f.shap_contribution);return `<div class="factor"><div><b>${esc(f.etiqueta||f.feature)}</b><small>${n>=0?'+':''}${n.toFixed(5)} · ${n>=0?'Eleva':'Reduce'} la salida del modelo</small></div><div class="factor-track"><div class="factor-fill ${n>=0?'factor-up':'factor-down'}" style="width:${Math.min(100,Math.round(Math.abs(n)/max*100))}%"></div></div></div>`;}).join('')}<p class="micro">Aditividad: ${Number(r.auditoria_shap.error_aditividad).toFixed(8)} · Duración: ${esc(r.latencia_ms)} ms. Ninguna evaluación, predicción o cobro fue añadido a la base operativa.</p>${window.LLWaterfall?window.LLWaterfall.render({ ...r, contribuciones:r.todos_aportes }):""}`;
  }catch(err){notify(err.message,true);}finally{button.disabled=false;button.textContent='Ejecutar explicación retrospectiva con Stacking + SHAP';}
}
$('hist-consult').addEventListener('click',()=>{historical.offset=0;loadHistory();});
$('hist-client').addEventListener('change',()=>{historical.offset=0;loadHistory();});
$('hist-prev').addEventListener('click',()=>{historical.offset=Math.max(0,historical.offset-historical.limit);loadHistory();});
$('hist-next').addEventListener('click',()=>{if(historical.offset+historical.limit<historical.total){historical.offset+=historical.limit;loadHistory();}});
$('hist-body').addEventListener('click',e=>{const b=e.target.closest('[data-history-operation]');if(b)openHistoricalOperation(b.dataset.historyOperation);});
$('hist-explain').addEventListener('click',explainHistoricalOperation);
$('clients-body').addEventListener('click',e=>{const b=e.target.closest('[data-client-hist]');if(!b)return;activateTab('historial');$('hist-client').value=b.dataset.clientHist;historical.offset=0;loadHistory();});
const PAGE_GROUPS = Object.freeze({
  resumen:'inicio',pedidos:'pedidos',clientes:'clientes',perfil:'clientes',historial:'clientes',
  pagos:'cobros',modelo:'credito',olap:'reportes',usuarios:'administracion',
  auditoria:'administracion','mi-cuenta':'cuenta'
});
const PAGE_LABELS = Object.freeze({
  resumen:['Inicio','Todo lo importante para el trabajo diario.'],
  pedidos:['Pedidos','Registrar solicitudes y revisar entregas.'],
  clientes:['Clientes','Consultar datos y condiciones comerciales.'],
  perfil:['Situación del cliente','Saldos y antecedentes operativos por separado.'],
  historial:['Antecedentes de referencia','Información histórica independiente de las operaciones actuales.'],
  pagos:['Cobros','Registrar pagos y consultar movimientos.'],
  modelo:['Evaluar crédito','Revisar riesgo y decisiones permitidas.'],
  olap:['Reportes','Indicadores de evaluaciones guardadas.'],
  usuarios:['Administración','Personal, accesos y gestión autorizada.'],
  auditoria:['Actividad y excepciones','Registros de actividad y situaciones por revisar.'],
  'mi-cuenta':['Mi cuenta','Actualizar tus datos de acceso con seguridad.']
});
function closeMobileNav(){
  $('app-sidebar')?.classList.remove('mobile-open');
  $('mobile-nav-toggle')?.setAttribute('aria-expanded','false');
}
function activateTab(name){
  if(['usuarios','auditoria'].includes(name) && currentUser?.rol_acceso!=='PROPIETARIO')return;
  if(!document.getElementById(`tab-${name}`))return;
  if(name!=='usuarios')hideOneTimeSecret();
  const group=PAGE_GROUPS[name]||'inicio';
  document.querySelectorAll('[data-tab]').forEach(x=>{
    const active=x.dataset.tab===name;
    x.classList.toggle('active',active);
    if(x.closest('.app-sidebar')){
      if(active)x.setAttribute('aria-current','page');else x.removeAttribute('aria-current');
    }
  });
  document.querySelectorAll('.app-nav > button').forEach(x=>{
    x.classList.toggle('section-active',x.dataset.group===group);
  });
  document.querySelectorAll('.app-subnav').forEach(x=>x.classList.toggle('current',x.dataset.parent===group));
  document.querySelectorAll('.tab').forEach(x=>x.classList.toggle('hidden',x.id!==`tab-${name}`));
  $('account-link')?.classList.toggle('account-active',name==='mi-cuenta');
  $('account-link')?.setAttribute('aria-current',name==='mi-cuenta'?'page':'false');
  $('current-page-title').textContent=PAGE_LABELS[name]?.[0]||'Los Linos';
  $('current-page-hint').textContent=PAGE_LABELS[name]?.[1]||'';
  $('notice').classList.add('hidden');
  closeMobileNav();
  if(name==='historial')refStatus();
  if(name==='olap')loadOlap();
  if(name==='auditoria' && currentUser?.rol_acceso==='PROPIETARIO')loadAudit();
  if(name==='usuarios' && currentUser?.rol_acceso==='PROPIETARIO')loadManagedUsers();
}

/* Fase 5A: indicadores del datamart; nunca transforma el Excel en transacciones. */
function olapGroup(id, rows, labelKey){
  const el=$(id);
  const sum=rows.reduce((acc,row)=>acc+Number(row.cantidad),0);
  if(!sum){el.innerHTML='<p class="micro">Sin evaluaciones sincronizadas para esta dimensión.</p>';return;}
  el.innerHTML=rows.map(r=>{
    const qty=Number(r.cantidad);
    const pct=100*qty/sum;
    return `<div class="olap-bar"><div><strong>${esc(r[labelKey])}</strong><span>${esc(qty)} · ${pct.toFixed(1)}%</span></div><div class="olap-track"><div style="width:${Math.min(100,pct)}%"></div></div></div>`;
  }).join('');
}
async function loadOlap(){
  try{
    const d=await api('/api/olap/estado');
    $('olap-state').textContent=`Fuente: ${d.fuente}. Evaluaciones totales en OLTP: ${d.evaluaciones_oltp}; versiones vigentes: ${d.evaluaciones_vigentes??d.evaluaciones_oltp}; versiones históricas: ${d.versiones_historicas??0}; hechos en OLAP: ${d.hechos_olap}. Último ETL: ${d.ultima_ejecucion_etl||'No registrado'}. ${d.sincro_pendiente?'Sincronización pendiente o no comprobada.':''} Modo ETL: ${d.auto_etl_habilitado?'AUTOMÁTICO tras pagos, rectificaciones, anulaciones, predicciones y decisiones.':'MANUAL; para activar el automático, configure AUTO_ETL_ENABLED=1 y reinicie el servidor.'} ${d.advertencia_frescura}`;
    $('olap-metrics').innerHTML=`<div><small>Evaluaciones incluidas</small><strong>${esc(d.hechos_olap)}</strong><p class="ll-olap-kpi-note">Registros disponibles en los reportes sincronizados.</p></div>
      <div><small>Importe asociado a evaluaciones</small><strong>${currency(d.monto_total_evaluado_soles)}</strong><p class="ll-olap-kpi-note">No representa ventas realizadas ni dinero desembolsado.</p></div>
      <div><small>Saldo previo al evaluar</small><strong>${currency(d.saldo_previo_al_evaluar_soles)}</strong><p class="ll-olap-kpi-note">No representa la deuda actual de los clientes.</p></div>
      <div><small>Riesgo estimado promedio</small><strong>${d.probabilidad_media===null?'Sin datos':(Number(d.probabilidad_media)*100).toFixed(2)+'%'}</strong><p class="ll-olap-kpi-note">Promedio predictivo; no es morosidad observada.</p></div>`;
    olapGroup('olap-risk',d.por_riesgo,'categoria');
    olapGroup('olap-segments',d.por_segmento,'segmento');
    olapGroup('olap-routes',d.por_vuelta,'vuelta');
    olapGroup('olap-months',d.por_mes,'mes');
    $('olap-sync').disabled=currentUser?.rol_acceso!=='PROPIETARIO';
  }catch(err){$('olap-state').textContent=`Error de consulta: ${err.message}`;}
}
$('olap-refresh').addEventListener('click',loadOlap);
$('olap-preview').addEventListener('click',async()=>{
  const el=$('olap-etl-result');el.classList.remove('hidden');
  try{
    const p=await api('/api/olap/etl/diagnostico');
    el.innerHTML=`<strong>Diagnóstico sin escrituras:</strong> ${esc(p.evaluaciones_oltp)} evaluación(es) OLTP, ${esc(p.aptas_para_etl)} aptas y ${esc(p.omitidas.length)} omitidas.<p class="micro">${esc(p.advertencia)}</p>`+
      (p.omitidas.length?`<ul>${p.omitidas.map(x=>`<li>#${esc(x.id_evaluacion)}: ${esc(x.motivo)}</li>`).join('')}</ul>`:'');
  }catch(err){el.textContent=err.message;}
});
$('olap-sync').addEventListener('click',async()=>{
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  if(!window.confirm('¿Reconstruir las 7 tablas OLAP a partir de las evaluaciones operativas guardadas? No se importará el Excel histórico.'))return;
  const btn=$('olap-sync');btn.disabled=true;
  try{
    const out=await api('/api/olap/etl/sincronizar',{method:'POST'});
    $('olap-etl-result').classList.remove('hidden');
    $('olap-etl-result').textContent=`ETL finalizado: ${out.hechos_cargados} hecho(s) de evaluaciones guardadas; ${out.omitidas.length} omitidas. Se conservó OLTP; se añadió una entrada de auditoría.`;
    await loadOlap();
  }catch(err){$('olap-etl-result').classList.remove('hidden');$('olap-etl-result').textContent=`Error de ETL: ${err.message}`;}
  finally{btn.disabled=currentUser?.rol_acceso!=='PROPIETARIO';}
});

/* Fase 6A / CU-09: evidencias OLTP y tiempos reales auditados. */
const auditPage = {offset:0, limit:20, total:0};
function auditParams(){
  const args = new URLSearchParams();
  if($('audit-from').value) args.set('desde',$('audit-from').value);
  if($('audit-to').value) args.set('hasta',$('audit-to').value);
  if($('audit-action').value) args.set('accion',$('audit-action').value);
  if($('audit-user').value) args.set('id_usuario',$('audit-user').value);
  return args;
}
async function loadAudit(){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const status=$('audit-status'); status.textContent='Consultando registros operativos...';
  const query=auditParams();
  try {
    const paged=new URLSearchParams(query);
    paged.set('limite',auditPage.limit);
    paged.set('desplazamiento',auditPage.offset);
    const [rows,summary]=await Promise.all([
      api('/api/auditoria/registros?'+paged.toString()),
      api('/api/auditoria/resumen?'+query.toString()),
    ]);
    auditPage.total=rows.total;
    status.textContent=`${summary.total_eventos} evento(s) operativos filtrados · ${summary.usuarios_con_eventos} usuario(s) con actividad. ${summary.advertencia}`;
    $('audit-metrics').innerHTML=`<div><small>Eventos de auditoría</small><strong>${esc(summary.total_eventos)}</strong></div>
      <div><small>Evaluaciones con duración registrada</small><strong>${esc(summary.evaluaciones_con_tiempo_registrado)}</strong></div>
      <div><small>Latencia media de evaluación</small><strong>${summary.latencia_media_ms===null?'Sin mediciones':esc(summary.latencia_media_ms)+' ms'}</strong></div>
      <div><small>Latencia p95 (muestra registrada)</small><strong>${summary.latencia_p95_ms===null?'Sin mediciones':esc(summary.latencia_p95_ms)+' ms'}</strong></div>
      <div><small>Evaluaciones &gt; 2,000 ms</small><strong>${esc(summary.evaluaciones_sobre_2000_ms)}</strong></div>
      <div><small>Acciones diferentes</small><strong>${esc(summary.por_accion.length)}</strong></div>`;
    $('audit-body').innerHTML=rows.registros.length?rows.registros.map(r=>`<tr>
      <td>${esc(r.id_auditoria)}</td><td>${esc(r.fecha_hora)}</td><td>${esc(r.usuario)}<br><small>${esc(r.rol)} · ID ${esc(r.id_usuario)}</small></td>
      <td>${esc(r.tipo_accion)}</td><td>${esc(r.entidad_afectada)}</td><td class="audit-long">${esc(r.detalle_accion||'—')}</td>
    </tr>`).join(''):'<tr><td colspan="6">Sin eventos con los filtros actuales.</td></tr>';
    $('audit-count').textContent=`${rows.total} evento(s)`;
    $('audit-page').textContent=rows.total?`${auditPage.offset+1}–${Math.min(auditPage.offset+auditPage.limit,rows.total)} de ${rows.total}`:'Sin registros';
    $('audit-prev').disabled=auditPage.offset===0;
    $('audit-next').disabled=auditPage.offset+auditPage.limit>=auditPage.total;
  }catch(err){status.textContent=`No se pudo consultar: ${err.message}`;}
}
async function loadAuditActions(){
  try{
    const d=await api('/api/auditoria/acciones');
    $('audit-action').innerHTML='<option value="">Todas las acciones</option>'+d.tipos_accion.map(a=>`<option value="${esc(a)}">${esc(a)}</option>`).join('');
  }catch(err){$('audit-status').textContent=`Error al cargar acciones: ${err.message}`;}
}
async function downloadAudit(format){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const link='/api/auditoria/exportar?formato='+encodeURIComponent(format)+'&'+auditParams().toString();
  const status=$('audit-status');
  status.textContent='Preparando exportación privada...';
  try{
    const r=await fetch(link,{credentials:'same-origin',cache:'no-store'});
    if(!r.ok){let d={};try{d=await r.json();}catch{}throw new Error(typeof d.detail==='string'?d.detail:'Error de exportación '+r.status);}
    const blob=await r.blob(), objectUrl=URL.createObjectURL(blob);
    try{
      const a=document.createElement('a'); a.href=objectUrl; a.download='los_linos_auditoria.'+format;
      document.body.appendChild(a);a.click();a.remove();
    }finally{setTimeout(()=>URL.revokeObjectURL(objectUrl),1000);}
    status.textContent='Exportación generada con registros reales de auditoría. Guarda el archivo de forma privada.';
  }catch(err){status.textContent=`No se exportó: ${err.message}`;}
}
/* CU-09 Fase 7H: solo lectura, no genera evaluaciones ni sincroniza OLAP. */
const auditCyclesPage={limit:20,offset:0,total:0};
function durationLabel(value){
  const ms=Number(value);
  return value===null || value===undefined || !Number.isFinite(ms) ?
    'No verificable' : `${ms.toLocaleString('es-PE')} ms`;
}
async function loadAuditCycles(){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const status=$('audit-cycle-status');status.textContent='Consultando ciclos auditados...';
  try{
    const d=await api(`/api/auditoria/ciclos?limite=${auditCyclesPage.limit}&desplazamiento=${auditCyclesPage.offset}`);
    auditCyclesPage.total=d.total;
    $('audit-cycle-metrics').innerHTML=`<div><small>Evaluaciones de esta página</small><strong>${esc(d.resumen_pagina.evaluaciones_mostradas)}</strong></div>
      <div><small>Ciclos con tiempos verificables</small><strong>${esc(d.resumen_pagina.con_decision_y_inicio_auditados)}</strong></div>
      <div><small>Decisiones humanas pendientes</small><strong>${esc(d.resumen_pagina.pendientes_propietario)}</strong></div>
      <div><small>Evidencias incompletas</small><strong>${esc(d.resumen_pagina.sin_evidencia_completa)}</strong></div>`;
    $('audit-cycle-body').innerHTML=d.ciclos.length?d.ciclos.map(c=>`<tr>
      <td>Evaluación #${esc(c.id_evaluacion)}<br><small>Pedido ${c.id_pedido==null?'no identificado':'#'+esc(c.id_pedido)}</small></td>
      <td>${esc(c.estado_evaluacion)}<br><small>${esc(c.estado_ciclo)}</small></td>
      <td>${esc(c.tipo_decision)}</td>
      <td>${esc(durationLabel(c.duracion_registro_a_decision_ms))}</td>
      <td>${esc(durationLabel(c.duracion_evaluacion_a_decision_ms))}</td>
      <td>${esc(c.latencia_ia_aproximada?'≈ ':'')}${esc(durationLabel(c.latencia_ia_ms))}</td>
      <td><button type="button" class="outline" data-audit-cycle="${esc(c.id_evaluacion)}">Ver marcas</button></td>
    </tr>`).join(''):'<tr><td colspan="6">No hay evaluaciones guardadas.</td></tr>';
    $('audit-cycle-page').textContent=d.total?`${auditCyclesPage.offset+1}–${Math.min(auditCyclesPage.offset+auditCyclesPage.limit,d.total)} de ${d.total}`:'Sin ciclos';
    $('audit-cycle-prev').disabled=auditCyclesPage.offset===0;
    $('audit-cycle-next').disabled=auditCyclesPage.offset+auditCyclesPage.limit>=d.total;
    status.textContent=d.nota+' Se excluyen las reproducciones retrospectivas no persistidas.';
  }catch(err){status.textContent=`No se pudieron consultar ciclos: ${err.message}`;}
}
$('audit-cycle-body').addEventListener('click',async (event)=>{
  const button=event.target.closest('[data-audit-cycle]');
  if(!button || !event.currentTarget.contains(button))return;
  const id=Number(button.dataset.auditCycle);
  if(!Number.isSafeInteger(id)||id<=0)return;
  const box=$('audit-cycle-detail');box.classList.remove('hidden');box.textContent='Consultando marcas...';
  try{
    const d=await api(`/api/auditoria/ciclos/${id}`);
    const warnings=d.advertencias?.length?
      `<p><strong>Limitaciones:</strong> ${d.advertencias.map(x=>esc(x)).join(' · ')}</p>`:'';
    box.innerHTML=`<strong>Evaluación #${esc(d.id_evaluacion)} · Pedido ${d.id_pedido==null?'no identificado':'#'+esc(d.id_pedido)}</strong>
      <p>Registro del pedido: ${esc(d.fecha_registro_pedido||'No verificado')} · Evaluación: ${esc(d.fecha_evaluacion_auditada||'No verificada')} · Decisión: ${esc(d.fecha_decision_auditada||'Pendiente o sin evidencia')}.</p>
      <p><strong>Estado:</strong> ${esc(d.estado_ciclo)} · <strong>Origen:</strong> ${esc(d.tipo_decision)}</p>
      <p>${esc(d.alcance)}</p>${warnings}`;
    box.scrollIntoView({behavior:'smooth',block:'nearest'});
  }catch(error){box.textContent=`No se pudo consultar el ciclo: ${error.message}`;}
});
/* Fase 7O — bandeja de alertas no mutantes, solo propietario. */
const exceptionsPage={offset:0,limit:20,total:0};
async function loadCommercialExceptions(){
  if(currentUser?.rol_acceso!=='PROPIETARIO') return;
  const state=$('audit-exception-status'); state.textContent='Inspeccionando pedidos operativos...';
  const params=new URLSearchParams({limite:exceptionsPage.limit,
    desplazamiento:exceptionsPage.offset,prioridad:$('audit-exception-priority').value});
  try{
    const d=await api('/api/auditoria/excepciones-comerciales?'+params.toString());
    exceptionsPage.total=d.total_filtrado;
    state.textContent=`${esc(d.pedidos_inspeccionados)} pedido(s) inspeccionados. ${esc(d.advertencia)}`;
    $('audit-exception-metrics').innerHTML=`<div><small>Prioridad alta</small><strong>${esc(d.resumen_por_prioridad.ALTA)}</strong></div>
      <div><small>Revisión</small><strong>${esc(d.resumen_por_prioridad.REVISION)}</strong></div>
      <div><small>Informativas</small><strong>${esc(d.resumen_por_prioridad.INFORMATIVA)}</strong></div>`;
    $('audit-exception-body').innerHTML=d.pedidos.length?d.pedidos.map(p=>`<tr>
      <td><strong>Pedido #${esc(p.id_pedido)}</strong><br><small>Cliente #${esc(p.id_cliente)} · ${esc(p.nombre_cliente)}</small></td>
      <td>${esc(p.estado_operativo)}<br><small>Exposición: ${currency(p.saldo_operativo_soles)}</small></td>
      <td>${esc(p.prioridad)}</td>
      <td>${p.incidencias.map(a=>`<div><strong>${esc(a.codigo)}</strong> · ${esc(a.detalle)}</div>`).join('')}</td>
    </tr>`).join(''):'<tr><td colspan="4">No se encontraron alertas en este filtro de la ventana revisada.</td></tr>';
    $('audit-exception-page').textContent=d.total_filtrado?`${d.desplazamiento+1}–${Math.min(d.desplazamiento+d.limite,d.total_filtrado)} de ${d.total_filtrado}`:'Sin alertas';
    $('audit-exception-prev').disabled=exceptionsPage.offset===0;
    $('audit-exception-next').disabled=exceptionsPage.offset+exceptionsPage.limit>=exceptionsPage.total;
  }catch(error){state.textContent=`No se pudieron consultar excepciones: ${error.message}`;}
}
$('audit-exceptions-load').addEventListener('click',()=>{exceptionsPage.offset=0;loadCommercialExceptions();});
$('audit-exception-priority').addEventListener('change',()=>{exceptionsPage.offset=0;loadCommercialExceptions();});
$('audit-exception-prev').addEventListener('click',()=>{exceptionsPage.offset=Math.max(0,exceptionsPage.offset-exceptionsPage.limit);loadCommercialExceptions();});
$('audit-exception-next').addEventListener('click',()=>{if(exceptionsPage.offset+exceptionsPage.limit<exceptionsPage.total){exceptionsPage.offset+=exceptionsPage.limit;loadCommercialExceptions();}});

$('audit-cycles-load').addEventListener('click',()=>{auditCyclesPage.offset=0;loadAuditCycles();});
$('audit-cycle-prev').addEventListener('click',()=>{auditCyclesPage.offset=Math.max(0,auditCyclesPage.offset-auditCyclesPage.limit);loadAuditCycles();});
$('audit-cycle-next').addEventListener('click',()=>{if(auditCyclesPage.offset+auditCyclesPage.limit<auditCyclesPage.total){auditCyclesPage.offset+=auditCyclesPage.limit;loadAuditCycles();}});

$('audit-apply').addEventListener('click',()=>{auditPage.offset=0;loadAudit();});
$('audit-prev').addEventListener('click',()=>{auditPage.offset=Math.max(0,auditPage.offset-auditPage.limit);loadAudit();});
$('audit-next').addEventListener('click',()=>{if(auditPage.offset+auditPage.limit<auditPage.total){auditPage.offset+=auditPage.limit;loadAudit();}});
$('audit-csv').addEventListener('click',()=>downloadAudit('csv'));
$('audit-json').addEventListener('click',()=>downloadAudit('json'));

/* Fase 7A — CU-01: administración y autocuidado de cuentas. */
function hideOneTimeSecret(){
  const p=$('user-onetime-secret');
  p.classList.add('hidden');$('user-onetime-value').textContent='';
  $('user-onetime-note').textContent='';
}
function displayOneTimeSecret(data){
  hideOneTimeSecret();
  $('user-onetime-value').textContent=data.contrasena_temporal;
  $('user-onetime-note').textContent=`Cuenta ${data.usuario.nombre_completo}. ${data.aviso}`;
  $('user-onetime-secret').classList.remove('hidden');
  $('user-onetime-secret').scrollIntoView({behavior:'smooth',block:'center'});
}
$('user-secret-hide').addEventListener('click',hideOneTimeSecret);
async function loadManagedUsers(){
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  try{
    managedUsers=await api('/api/usuarios');
    $('users-body').innerHTML=managedUsers.length?managedUsers.map(u=>{
      const isMe=u.id_usuario===currentUser.id_usuario;
      return `<tr><td>${esc(u.id_usuario)}</td><td>${esc(u.nombre_completo)}${isMe?' (tú)':''}</td>
        <td>${esc(u.rol_acceso)}</td><td>${u.estado_activo?'Activa':'Desactivada'}</td>
        <td>${isMe?'<small>Modifica en Mi cuenta</small>':`<button type="button" class="inline-link" data-edit-user="${esc(u.id_usuario)}">Editar</button> ·
        <button type="button" class="inline-link" data-reset-user="${esc(u.id_usuario)}">Restablecer clave</button>`}</td></tr>`;
    }).join(''):'<tr><td colspan="5">No existen cuentas.</td></tr>';
  }catch(error){$('users-body').innerHTML=`<tr><td colspan="5">${esc(error.message)}</td></tr>`;}
}
$('users-refresh').addEventListener('click',loadManagedUsers);
$('user-create-form').addEventListener('submit',async e=>{
  e.preventDefault(); if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const f=e.currentTarget, btn=f.querySelector('button[type="submit"]');btn.disabled=true;
  try{
    const data=await api('/api/usuarios',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(f)))});
    f.reset();await loadManagedUsers();displayOneTimeSecret(data);
  }catch(error){notify(error.message,true);}finally{btn.disabled=false;}
});
$('users-body').addEventListener('click',async e=>{
  if(currentUser?.rol_acceso!=='PROPIETARIO')return;
  const edit=e.target.closest('[data-edit-user]');
  if(edit){
    const u=managedUsers.find(x=>String(x.id_usuario)===edit.dataset.editUser);
    if(!u)return;
    const f=$('user-edit-form');f.elements.id_usuario.value=u.id_usuario;
    f.elements.nombre_completo.value=u.nombre_completo;
    f.elements.rol_acceso.value=u.rol_acceso;
    f.elements.estado_activo.value=String(u.estado_activo);
    $('user-edit-id').textContent=`#${u.id_usuario}`;
    f.classList.remove('hidden');$('user-edit-help').classList.add('hidden');
    f.scrollIntoView({behavior:'smooth',block:'center'});
  }
  const reset=e.target.closest('[data-reset-user]');
  if(reset){
    const u=managedUsers.find(x=>String(x.id_usuario)===reset.dataset.resetUser);
    if(!u||!window.confirm(`¿Restablecer la contraseña de ${u.nombre_completo}? Sus sesiones anteriores dejarán de funcionar.`))return;
    reset.disabled=true;
    try{
      const data=await api(`/api/usuarios/${encodeURIComponent(u.id_usuario)}/restablecer-clave`,{method:'POST'});
      displayOneTimeSecret(data);
    }catch(error){notify(error.message,true);}finally{reset.disabled=false;}
  }
});
$('user-edit-cancel').addEventListener('click',()=>{
  $('user-edit-form').classList.add('hidden');$('user-edit-help').classList.remove('hidden');
});
$('user-edit-form').addEventListener('submit',async e=>{
  e.preventDefault(); const f=e.currentTarget;
  const id=f.elements.id_usuario.value;
  const body={nombre_completo:f.elements.nombre_completo.value,
    rol_acceso:f.elements.rol_acceso.value,estado_activo:f.elements.estado_activo.value==='true'};
  if(!window.confirm(`¿Guardar cambios de la cuenta #${id}? Las sesiones anteriores dejarán de funcionar si cambia su estado, rol o nombre.`))return;
  const btn=f.querySelector('button[type="submit"]');btn.disabled=true;
  try{
    await api(`/api/usuarios/${encodeURIComponent(id)}`,{method:'PATCH',body:JSON.stringify(body)});
    hideOneTimeSecret();f.classList.add('hidden');$('user-edit-help').classList.remove('hidden');
    await loadManagedUsers();notify('Cuenta actualizada y cambio auditado.');
  }catch(error){notify(error.message,true);}finally{btn.disabled=false;}
});
$('own-password-form').addEventListener('submit',async e=>{
  e.preventDefault(); const f=e.currentTarget, btn=f.querySelector('button[type="submit"]');btn.disabled=true;
  try{
    const data=await api('/api/auth/cambiar-clave',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(f)))});
    csrf=data.csrf_token;f.reset();setSession(data.usuario);notify(data.mensaje);
  }catch(error){notify(error.message,true);}finally{btn.disabled=false;}
});
$('own-login-form').addEventListener('submit',async e=>{
  e.preventDefault();const f=e.currentTarget, btn=f.querySelector('button[type="submit"]');btn.disabled=true;
  try{
    const data=await api('/api/auth/cambiar-usuario',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(f)))});
    csrf=data.csrf_token;f.elements.contrasena_actual.value='';setSession(data.usuario);notify(data.mensaje);
  }catch(error){notify(error.message,true);}finally{btn.disabled=false;}
});

document.querySelectorAll('[data-tab]').forEach(button=>button.addEventListener('click',()=>activateTab(button.dataset.tab)));
$('mobile-nav-toggle')?.addEventListener('click',()=>{
  const sidebar=$('app-sidebar');
  const isOpen=sidebar.classList.toggle('mobile-open');
  $('mobile-nav-toggle').setAttribute('aria-expanded',String(isOpen));
});
document.addEventListener('click',event=>{
  const button=event.target.closest('[data-quick-tab]');
  if(!button)return;
  const dest=button.dataset.quickTab;
  if(['usuarios','auditoria'].includes(dest) && currentUser?.rol_acceso!=='PROPIETARIO')return;
  activateTab(dest);
  const target=button.dataset.quickFocus && $(button.dataset.quickFocus);
  if(target && target.offsetParent!==null){target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'});}
});

(async()=>{try{const user=await api('/api/auth/me');setSession(user);await showEnvironment();await loadAll();if(user?.rol_acceso==='PROPIETARIO')await loadAuditActions();}catch(err){setSession(null);}})();


/* 8C2: ADMINISTRACION AVANZADA */
(function () {
  const root = document.getElementById('tab-auditoria');
  const avanzado = document.getElementById('admin-advanced-view');
  const botonActividad = document.getElementById('admin-show-activity');
  const botonAvanzado = document.getElementById('admin-show-advanced');

  if (!root || !avanzado || !botonActividad || !botonAvanzado) {
    return;
  }

  const panelesActividad = Array.from(root.children).filter(
    el => el.classList.contains('panel') && el !== avanzado
  );

  function mostrar(seccion) {
    const esAvanzado = seccion === 'avanzado';

    panelesActividad.forEach(el => {
      el.classList.toggle('hidden', esAvanzado);
    });

    avanzado.classList.toggle('hidden', !esAvanzado);

    botonActividad.setAttribute(
      'aria-pressed', String(!esAvanzado)
    );

    botonAvanzado.setAttribute(
      'aria-pressed', String(esAvanzado)
    );

    if (esAvanzado) {
      const detalles = document.getElementById(
        'olap-advanced-report-tools'
      );

      if (detalles) detalles.open = true;

      // Reutiliza el evento ya existente de Reportes.
      // No crea nuevas rutas ni modifica permisos.
      document.getElementById('olap-refresh')?.click();
    }
  }

  botonActividad.addEventListener('click', () => {
    mostrar('actividad');
  });

  botonAvanzado.addEventListener('click', () => {
    mostrar('avanzado');
  });

  mostrar('actividad');
})();
