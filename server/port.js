(function () {
    'use strict';
    function byId(id) {return document.getElementById(id);}
    function get(node, name) {return node.getAttribute('data-' + name);}
    var dispersionShip = byId('dispersion-ship');
    if (dispersionShip) {
        dispersionShip.onchange = function () {
            byId('dispersion-percent').value = get(this.options[this.selectedIndex], 'percent');
        };
        dispersionShip.onchange();
        return;
    }
    var groups = document.querySelectorAll('.categories button'), tiles = document.querySelectorAll('.tile'),
        nation = byId('nation'), level = byId('level'), search = byId('search'), page = document.body.className,
        currency = byId('currency'), current = 0, selected = null, form = byId('order'), amount = byId('amount'), buy = byId('buy'),
        modal = byId('modal'), pending = false, i, previous;
    function trim(s) {return s.toLowerCase().replace(/[\s　]/g, '');}
    function filter() {
        var category = groups[current], group = category ? get(category,'group') : '', kind = category ? get(category,'kind') : '',
            query = trim(search.value), isShip = kind !== 'Premium' && (page !== 'armory' || kind === 'Ship' || kind === 'Skin'),
            found = 0, item, show, i;
        for(i=0;i<groups.length;i++) groups[i].className = i === current ? 'active' : '';
        if (nation) {
            nation.style.display = level.style.display = isShip ? '' : 'none';
        }
        if (currency) currency.style.display = kind === 'Ship' ? '' : 'none';
        for(i=0;i<tiles.length;i++) {
            item = tiles[i];
            show = (!kind || get(item,'kind') === kind) && (!group || get(item,'group') === group)
                && (!isShip || !nation || !nation.value || nation.value === get(item,'nation'))
                && (!isShip || !level || !level.value || level.value === get(item,'level'))
                && (kind !== 'Ship' || !currency || !currency.value || currency.value === get(item,'currency'))
                && (!query || item.searchText.indexOf(query) > -1);
            if(show) found++;
            item.style.display = show ? '' : 'none';
        }
        byId('heading').textContent = category ? category.lastChild.nodeValue : '全部';
        byId('found').textContent = '共 ' + found + ' 项';
        byId('empty').style.display = found ? 'none' : 'block';
        byId('grid').scrollTop = 0;
    }
    function reset() {
        search.value = '';
        if(nation) nation.value = level.value = '';
        if(currency) currency.value = '';
        filter();
    }
    function total() {
        var unit = Number(get(selected, 'price')), n = Number(amount.value), price = selected.querySelector('.price');
        var out = byId('total');
        out.textContent = '';
        if(price) {
            var span = price.cloneNode(true);
            span.childNodes[1].nodeValue = String(unit * (n > 0 && n <= Number(amount.max) && !(n%1) ? n : 1)).replace(/\B(?=(\d{3})+(?!\d))/g, ',') + ' ';
            out.appendChild(span);
        }
        if(page === 'shop' && get(selected,'locate') === '1') {
            out.textContent = '';
            buy.disabled = pending;
        } else {
            buy.disabled = pending || !amount.validity.valid || get(selected,'buy') !== '1';
        }
    }
    function showDetail() {
        selected = this;
        var label = selected.querySelector('.action').textContent, ok = get(selected, 'buy') === '1',
            desc = selected.querySelector('.description').textContent;
        byId('info').textContent = selected.querySelector('.cap').textContent;
        byId('name').textContent = selected.querySelector('.tileName').textContent;
        byId('note').textContent = selected.querySelector('.note').textContent;
        byId('preview').textContent = '';
        byId('preview').appendChild(selected.querySelector('.art').cloneNode(true));
        byId('desc').textContent = desc;
        byId('key').value = get(selected,'id');
        amount.value = '1';
        amount.max = Math.max(1,Number(get(selected,'limit')));
        byId('units').style.display = ok && Number(amount.max)>1 ? '' : 'none';
        buy.textContent = (ok ? '确认' : '') + label;
        if(page === 'shop') {
            var locate = get(selected,'locate') === '1', action = byId('shop-operation');
            action.disabled = false;
            action.value = locate ? 'locate' : 'buy';
            if(locate) buy.textContent = '在港口选中';
        }
        buy.style.display = page === 'profile' ? 'none' : '';
        total();
        modal.style.display = 'flex';
        byId('desc').scrollTop = 0;
    }
    window.hideDetail = function() {
        if(!pending) {
            modal.style.display = 'none';
            selected = null;
        }
    };
    modal.onclick = function(e) {if(e.target === modal) window.hideDetail();};
    document.onkeydown = function(e) {if(e.keyCode===27 && selected) {window.hideDetail();e.preventDefault();}};
    form.onsubmit = function() {
        if(!selected || buy.disabled || pending) return false;
        pending = true;
        buy.disabled = true;
        buy.textContent = '处理中…';
        try {
            sessionStorage.setItem('port-filter', JSON.stringify({page:page, group:current, query:search.value,
                country:nation ? nation.value : '', rank:level ? level.value : '',
                currency:currency ? currency.value : '', scroll:byId('grid').scrollTop}));
        } catch (e) {}
        return true;
    };
    for (i=0;i<groups.length;i++) {
        if(groups[i].className === 'active') current = i;
        groups[i].position = i;
        groups[i].onclick = function() {current = this.position;reset();};
    }
    for (i=0;i<tiles.length;i++) {
        var t=tiles[i];
        t.searchText = trim(t.querySelector('.tileName').textContent + t.querySelector('.cap').textContent + t.querySelector('.note').textContent);
        t.onclick = showDetail;
        t.tabIndex = 0;
        t.onkeydown = function(e) {if(e.keyCode === 13 || e.keyCode === 32) {e.preventDefault();this.click();}};
    }
    if(nation) nation.onchange = level.onchange = filter;
    if(currency) currency.onchange = filter;
    search.oninput = filter;
    byId('reset').onclick = reset;
    amount.oninput = amount.onchange = total;
    try {
        previous = JSON.parse(sessionStorage.getItem('port-filter'));
        sessionStorage.removeItem('port-filter');
    } catch(e) {}
    if(previous && previous.page===page && byId('message')) {
        if(previous.group<groups.length) current = previous.group;
        if(nation) {nation.value = previous.country;level.value = previous.rank;}
        if(currency) currency.value = previous.currency || '';
        search.value = previous.query || '';
        filter();
        byId('grid').scrollTop = previous.scroll;
    } else filter();
}());
