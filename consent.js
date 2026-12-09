/* Statystyki (GA4 przez Google tag GTM-KGWK3P3T) na podstronach. Kod Google jest pobierany DOPIERO po zgodzie.
   Ten sam klucz localStorage ('go-consent') co na stronie głównej. */
(function(){
  var TAG = 'GTM-KGWK3P3T', GA = 'G-FWF2H2Q84Q', KEY = 'go-consent';
  var local = ['localhost','127.0.0.1','[::1]'].indexOf(location.hostname) > -1 && !/[?&]gatest=1/.test(location.search);
  var started = false;
  var box = document.getElementById('consent');
  function read(){ try { return localStorage.getItem(KEY); } catch(e){ return null; } }
  function save(v){ try { localStorage.setItem(KEY, v); } catch(e){} }
  function start(){
    window['ga-disable-' + GA] = false;
    if (started || local) return;
    started = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function(){ window.dataLayer.push(arguments); };
    window.gtag('js', new Date());
    var sc = document.createElement('script');
    sc.async = true;
    sc.src = 'https://www.googletagmanager.com/gtm.js?id=' + TAG;
    document.head.appendChild(sc);
  }
  function stop(){
    window['ga-disable-' + GA] = true;
    var host = location.hostname, parts = host.split('.'), doms = ['', host, '.' + host];
    if (parts.length > 2) doms.push('.' + parts.slice(-2).join('.'));
    document.cookie.split(';').forEach(function(c){
      var n = c.split('=')[0].trim();
      if (n === '_ga' || n.indexOf('_ga_') === 0 || n === '_gid' || n === '_gat') {
        doms.forEach(function(d){
          document.cookie = n + '=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/' + (d ? '; domain=' + d : '');
        });
      }
    });
  }
  function show(){ if (box) box.hidden = false; }
  function hide(){ if (box) box.hidden = true; }
  var y = document.getElementById('consentYes'), n = document.getElementById('consentNo'), s = document.getElementById('consentSettings');
  if (y) y.addEventListener('click', function(){ save('granted'); hide(); start(); });
  if (n) n.addEventListener('click', function(){ save('denied'); hide(); stop(); });
  if (s) s.addEventListener('click', show);
  var v = read();
  if (v === 'granted') start();
  else { if (v === 'denied') stop(); else show(); }
})();
