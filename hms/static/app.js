(function(){
  if ('serviceWorker' in navigator) { window.addEventListener('load', function(){ navigator.serviceWorker.register('/service-worker.js').catch(function(){}); }); }
  document.addEventListener('submit', function(e){
    var c = e.target.getAttribute && e.target.getAttribute('data-confirm');
    if (c && !window.confirm(c)) e.preventDefault();
  });
  var b = document.getElementById('burger'), s = document.getElementById('side');
  if (b && s) b.addEventListener('click', function(){ s.classList.toggle('open'); });
  document.querySelectorAll('[data-fill]').forEach(function(el){
    el.addEventListener('click', function(){
      document.querySelector('input[name=email]').value = el.getAttribute('data-fill');
      document.querySelector('input[name=password]').value = 'demo123';
    });
  });
  document.querySelectorAll('[data-toggle-pw]').forEach(function(b){
    b.addEventListener('click', function(){ var i = document.getElementById('pw'); i.type = i.type === 'password' ? 'text' : 'password'; });
  });
  document.querySelectorAll('[data-print]').forEach(function(el){ el.addEventListener('click', function(){ window.print(); }); });
  // appointment form: filter doctors by department and load free time slots
  var dept = document.getElementById('f_dept_id'), doc = document.getElementById('f_doctor_id'),
      date = document.getElementById('f_date'), time = document.getElementById('f_time');
  function filterDocs(){
    if (!dept || !doc) return;
    Array.prototype.forEach.call(doc.options, function(o){
      var g = o.getAttribute('data-group');
      o.hidden = !!(dept.value && g && g !== dept.value);
    });
    if (doc.selectedOptions[0] && doc.selectedOptions[0].hidden) doc.value = '';
  }
  function loadSlots(){
    if (!doc || !date || !time || !doc.value || !date.value) return;
    var keep = time.getAttribute('data-current') || time.value;
    fetch('/appointments/slots?doctor_id=' + doc.value + '&date=' + date.value + '&exclude=' + (time.getAttribute('data-exclude') || ''))
      .then(function(r){ return r.json(); }).then(function(list){
        time.innerHTML = '';
        if (!list.length){ var o = document.createElement('option'); o.value = ''; o.textContent = 'No free slots on this day'; time.appendChild(o); return; }
        list.forEach(function(t){ var o = document.createElement('option'); o.value = t; o.textContent = t; if (t === keep) o.selected = true; time.appendChild(o); });
      });
  }
  if (dept) dept.addEventListener('change', function(){ filterDocs(); loadSlots(); });
  if (doc) doc.addEventListener('change', loadSlots);
  if (date) date.addEventListener('change', loadSlots);
  filterDocs(); loadSlots();
  // add-more prescription rows
  var add = document.getElementById('addrx');
  if (add) add.addEventListener('click', function(){
    var rows = document.getElementById('rxrows'), first = rows.querySelector('.rxrow'), c = first.cloneNode(true);
    c.querySelectorAll('input').forEach(function(i){ i.value = i.name === 'qty' ? '1' : ''; });
    rows.appendChild(c);
  });
})();
