
/* 8C2E3: PRESENTACION AISLADA DE REPORTES */
(function(){
  'use strict';

  function iniciar(){
    const estado=document.getElementById('olap-state');

    if(!estado) return;

    const detalles=document.createElement('details');
    detalles.id='olap-technical-details';
    detalles.className='advanced-disclosure';

    const titulo=document.createElement('summary');
    titulo.textContent='Ver detalles t\u00e9cnicos de actualizaci\u00f3n';

    const informacion=document.createElement('p');
    informacion.className='micro';

    detalles.append(titulo,informacion);
    estado.insertAdjacentElement('afterend',detalles);


    // 8D1_FEEDBACK_REPORTES
    const botonConsulta = document.getElementById('olap-refresh');
    const estadoConsulta = document.createElement('p');

    estadoConsulta.id = 'olap-consulta-feedback';
    estadoConsulta.className = 'micro';
    estadoConsulta.style.flex = '1 0 100%';
    estadoConsulta.style.margin = '4px 0 0';
    estadoConsulta.setAttribute('role', 'status');
    estadoConsulta.setAttribute('aria-live', 'polite');

    let consultando = false;

    if (botonConsulta) {
      botonConsulta.insertAdjacentElement('afterend', estadoConsulta);

      botonConsulta.addEventListener('click', function() {
        consultando = true;
        estadoConsulta.textContent =
          'Consultando los reportes disponibles...';
      });
    }

    function actualizar(){
      const original=estado.textContent.trim();

      const esReporte=original.startsWith('Fuente:');
      const esError=original.startsWith('Error de consulta:');

      if(!esReporte && !esError) return;

      informacion.textContent=original;

      if(esError){
        if (consultando) {
          estadoConsulta.textContent =
            'No se pudo completar la consulta. ' +
            'Revisa los detalles t\u00e9cnicos de actualizaci\u00f3n.';
          consultando = false;
        }

        estado.textContent=
          'No se pudieron consultar los reportes. '+
          'Intenta actualizar o abre los detalles tecnicos.';
        return;
      }

      const pendiente=original.includes(
        'Sincronizaci\u00f3n pendiente o no comprobada.'
      );

      const cantidad=original.match(
        /hechos en OLAP:\s*(\d+)/i
      );

      if (consultando) {
        estadoConsulta.textContent = pendiente
          ? 'Consulta completada. Hay cambios pendientes de ' +
            'sincronizaci\u00f3n. Los datos mostrados pueden ' +
            'no incluir las \u00faltimas modificaciones.'
          : 'Consulta completada correctamente. ' +
            'Se revisaron los reportes disponibles.';

        consultando = false;
      }

      let mensaje;

      if(pendiente){
        mensaje=
          'Hay informaci\u00f3n pendiente de actualizar o comprobar. '+
          'Los reportes podr\u00edan no incluir los \u00faltimos cambios.';
      }else if(cantidad && Number(cantidad[1])===0){
        mensaje='Todav\u00eda no hay evaluaciones incluidas en estos reportes.';
      }else{
        mensaje=
          'Los reportes muestran las evaluaciones procesadas. '+
          'Consulta la fecha de actualizaci\u00f3n antes de interpretar las cifras.';
      }

      let ultima='No registrada';

      if(original.includes('\u00daltimo ETL:')){
        const segmento=original.split('\u00daltimo ETL:')[1]
          .split('Modo ETL:')[0]
          .replace('Sincronizaci\u00f3n pendiente o no comprobada.','')
          .trim()
          .replace(/\.$/,'')
          .trim();

        if(segmento) ultima=segmento;
      }

      const inicioModo=original.indexOf('Modo ETL:');
      const finAutomatico='predicciones y decisiones.';
      const finManual='configure AUTO_ETL_ENABLED=1 y reinicie el servidor.';

      let fin=-1;
      let longitud=0;

      if(inicioModo>=0){
        const a=original.indexOf(finAutomatico,inicioModo);
        const m=original.indexOf(finManual,inicioModo);

        if(a>=0 && (m<0 || a<m)){
          fin=a;
          longitud=finAutomatico.length;
        }else if(m>=0){
          fin=m;
          longitud=finManual.length;
        }
      }

      const nota=fin>=0
        ?original.slice(fin+longitud).trim()
        :'';

      estado.textContent=
        mensaje+' \u00daltima actualizaci\u00f3n registrada: '+ultima+'.'+
        (nota?' Informaci\u00f3n adicional: '+nota:'')+
        (inicioModo>=0 && fin<0
          ?' Revisa los detalles t\u00e9cnicos para comprobar las advertencias.'
          :'');
    }

    const observador=new MutationObserver(actualizar);

    observador.observe(estado,{
      childList:true,
      characterData:true,
      subtree:true
    });

    actualizar();
  }

  if(document.readyState==='loading'){
    document.addEventListener('DOMContentLoaded',iniciar,{once:true});
  }else{
    iniciar();
  }
})();
