"""Real paper navigation, grouped visibility, scoped exports and stale refresh."""
import argparse
import csv
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]


def verify_bb72_study_tables(page):
    comparison = page.locator('.bb72-studies')
    deep_table = comparison.locator('[data-bb72-table=deep400]')
    width_table = comparison.locator('[data-bb72-table=width]')
    assert deep_table.is_visible() and width_table.is_visible()
    assert deep_table.locator('tbody tr').count() == width_table.locator('tbody tr').count() == 4
    assert deep_table.locator('tbody tr').first.get_by_text('35,185,806').is_visible()
    targets = [row.locator('td').nth(1).inner_text() for row in width_table.locator('tbody tr').all()]
    assert targets[:2] == ['50 logical errors', '50 logical errors'] and targets[3] == '50 logical errors'
    assert targets[2] in {'10 logical errors', '50 logical errors'}
    assert '50 logical errors' in width_table.locator('tbody tr').first.locator('td').last.inner_text()


def verify_bb72_decoder_comparison(page, catalog):
    comparison = page.locator('[data-bb72-table=decoders]')
    assert comparison.is_visible()
    assert comparison.locator('tbody tr').count() == 4
    assert 'per Z-memory shot' in comparison.inner_text()
    assert 'per logical qubit per syndrome round' in comparison.inner_text()
    assert all(name in comparison.inner_text() for name in
               ('OSD-CS7', 'K = 256', 'Relay-BP', 'Beam Search', 'PriorTilt'))
    measured = comparison.locator('tbody tr').nth(2)
    assert '50 logical errors' in measured.inner_text()
    assert all(measured.locator('td').nth(i).get_attribute('title') for i in (2, 3))
    css = page.locator('[data-bb72-table=css-decoders]')
    assert css.is_visible() and css.locator('tbody tr').count() == 2
    for row, rate in zip(css.locator('tbody tr').all(), (.05, .08)):
        for column, arm in enumerate(('relay-g0500-i20', 'beam-g0500-i05')):
            series = next(s for s in catalog['result_series'] if s.get('dataset_id') == 'bb72-fair-beam-relay-v2'
                          and s.get('code_id') == 'bb72' and s.get('source_decoder_id') == arm)
            point = next(p for p in series['points'] if p['x'] == rate)
            original = point.get('metadata', {}).get('precision_repeat', {}).get('original', point)
            assert f"{original['failures']:,} / {original['n']:,}" in row.locator('td').nth(column).inner_text()
    assert '81 / 512' in css.locator('tbody tr').first.inner_text()
    assert '82 / 512' in css.locator('tbody tr').first.inner_text()
    figure = page.locator('[data-figure=tinelli-bb72-pbit-reference]')
    assert figure.is_visible()
    assert figure.locator('.curve-group[data-visible=true]').count() == 6
    assert figure.locator('.point').count() == figure.locator('.error-bar').count() == 38
    assert 'syndrome round' in figure.inner_text()


def verify(output,url):
    output.mkdir(parents=True,exist_ok=False);checks=[];errors=[]
    catalog=json.loads((ROOT/'web/research/catalog.json').read_text())
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(accept_downloads=True,viewport={'width':1500,'height':1100})
        page.on('pageerror',lambda e:errors.append(str(e)))
        app=(ROOT/'web/research/app.js').read_text().replace('\nwire();', '\nwindow.testRefreshCatalog=c=>{S.catalog=c;fillSavedChoices();renderCards();};\nwire();')
        page.route('**/app.js',lambda r:r.fulfill(body=app,content_type='text/javascript'))
        page.goto(url+'#results');page.wait_for_function("document.querySelector('#catalog-status').textContent.includes('measured')")
        paper_years = [
            ('mackay-0304161-v3', 2004),
            ('roffe-2005-07016-v2', 2020),
            ('panteleev-2012-04068-v2', 2022),
            ('yao-2312-10950-v2', 2024),
            ('relaybp-2506-01779-v2', 2025),
            ('bpsf-2507-00254-v1', 2026),
            ('wursthorn-2026-asced', 2026),
            ('beamsearch-2512-07057-v2', 2026),
            ('priortilt-2611-13373-v1', 2026),
            ('tinelli-2611-26395-v1', 2026),
        ]
        titles = {paper['paper_id']: paper['title'] for paper in catalog['papers']}
        choices = [[paper_id, f'{titles[paper_id]} ({year})'] for paper_id, year in paper_years]
        read_options = '(options) => options.map(option => [option.value, option.label])'
        assert page.locator('#select-paper option').evaluate_all(read_options) == [['', 'Custom plots'], *choices]
        search = page.locator('#paper-search input')
        search.fill('2026')
        assert page.locator('#paper-search [role=option]').all_text_contents() == [label for _, label in choices[-5:]]
        page.locator('#select-paper').select_option('tinelli-2611-26395-v1')
        page.locator('#add-paper').click()
        assert page.locator('#select-additional-paper option').evaluate_all(read_options) == [['', 'Choose a paper'], *choices[:-1]]
        page.locator('#add-paper').click()
        checks.append('All paper selectors show publication years in chronological order and search supports the displayed year')
        verify_bb72_study_tables(page)
        verify_bb72_decoder_comparison(page, catalog)
        figures = {'tinelli-figure-3': 56, 'tinelli-tuned-100': 84,
                   'tinelli-asced-100': 56, 'tinelli-deep-400': 112}
        for figure_id, rows in figures.items():
            card = page.locator(f'[data-figure={figure_id}]')
            assert card.locator('.figure-panel').count() == 3
            assert card.locator('tbody tr').count() == rows
            assert card.locator('.paper-star').count() == (54 if figure_id == 'tinelli-figure-3' else 0)
            assert card.get_by_role('columnheader', name='Wrong logical predictions').count() == 1
        deep = page.locator('[data-figure=tinelli-deep-400]')
        assert 'Logical observation error rate' in deep.inner_text()
        assert 'interim' not in deep.inner_text().lower()
        assert page.locator('.paper-heading a').first.get_attribute('href') == 'https://arxiv.org/abs/2611.26395v1'
        paired = page.locator('[data-figure=tinelli-bp-core-holdout]')
        assert paired.locator('.figure-panel h4').all_text_contents() == [
            'BB72 · Z memory', 'Color d=5 · Z memory', 'Surface d=5 · Z memory']
        assert paired.locator('.point').count() == paired.locator('.error-bar').count() == 28
        assert paired.locator('.paper-star').count() == 0
        assert paired.locator('tbody tr').count() == 14
        assert paired.get_by_role('columnheader', name='Block failure reduction').count() == 1
        assert paired.locator('tbody tr td:nth-child(9)').evaluate_all(
            'cells => cells.every(cell => cell.scrollWidth <= cell.clientWidth)')
        metric = paired.get_by_role('combobox', name='Metric for plot', exact=False)
        metric.select_option('logical_rate')
        assert paired.get_by_role('columnheader', name='Logical error reduction').count() == 1
        assert paired.locator('.point').count() == paired.locator('.error-bar').count() == 28
        assert paired.locator('.point[aria-label*="failures 101,933"]').count() == 1
        assert paired.get_by_role('button', name='Damping only · d = 0.576684', exact=False).count() == 1
        with page.expect_download() as download:
            paired.get_by_role('button', name='Export visible table', exact=True).click()
        path = output/'tinelli-paired.csv'
        download.value.save_as(path)
        with path.open() as stream:
            exported = list(csv.DictReader(stream))
        assert len(exported) == 14
        assert sum(int(row['Paired shots'].replace(',', '')) for row in exported) == 36_284_672
        assert min(int(row[f'{arm} BP logical errors'].replace(',', ''))
                   for row in exported for arm in ('Source', 'Tuned')) == 38
        assert sum(row['Tuned BP settings'].startswith('Damping only') for row in exported) == 3
        fixed = page.locator('[data-figure=tinelli-bp-core-fixed-holdout]')
        assert fixed.locator('tbody tr').count() == 14
        assert fixed.get_by_role('columnheader', name='Block rescued / added').count() == 1
        assert fixed.get_by_role('combobox', name='Metric for plot', exact=False).locator('option[value=logical_rate]').count() == 0
        with page.expect_download() as download:
            fixed.get_by_role('button', name='Export visible table', exact=True).click()
        path = output/'tinelli-fixed-paired.csv'
        download.value.save_as(path)
        with path.open() as stream:
            fixed_export = list(csv.DictReader(stream))
        assert {r['Paired shots'] for r in fixed_export} == {'4,096'}
        for column, total in (('Source BP block failures', 4694), ('Tuned BP block failures', 1326)):
            assert sum(int(row[column].replace(',', '')) for row in fixed_export) == total
        fixed.locator('[data-select=input]').select_option('tinelli-color-memory-z')
        assert fixed.locator('tbody tr').count() == 5
        tuned = fixed.get_by_role('checkbox', name='Tuned BP', exact=False)
        tuned.uncheck()
        assert fixed.locator('tbody tr td:nth-child(5)').all_text_contents() == ['—'] * 5
        tuned.check()
        widths = page.locator('[data-figure=tinelli-bb72-ten]')
        assert widths.locator('.curve-group[data-visible=true]').count() == 8
        assert widths.locator('tbody tr').count() == widths.locator('.error-bar').count() == 32
        k256 = widths.locator('.curve-group[data-decoder=tinelli-bb72-ten-k256][data-visible=true]')
        assert k256.locator('.point').count() == 4
        with page.expect_download() as download:
            widths.get_by_role('button', name='Export visible table', exact=True).click()
        path = output/'tinelli-bb72-widths.csv'
        download.value.save_as(path)
        with path.open() as stream:
            exported = list(csv.DictReader(stream))
        assert len(exported) == 32
        assert [int(r['Wrong logical predictions']) for r in exported if 'K=256' in r['Series']] == [10, 10, 10, 15]
        reports = page.get_by_role('navigation', name='Supplemental results').get_by_role('link')
        assert reports.count() == 3
        assert all(page.request.get(link.get_attribute('href')).ok for link in reports.all())
        page.locator('#select-paper').select_option('')
        checks.append('Tinelli shows all 308 measured rows across separate source, tuned BP, aSCED and final 400-sweep plots')
        checks.append('Tinelli compares both 100-sweep BP arms at 14 resolved rates in block-failure and logical-error plots and CSV')
        checks.append('Tinelli shows all eight audited BB72 widths, exports the four K=256 endpoints and links three published reports')
        custom_input=page.locator('[data-plot]').first.locator('[data-select=input]').input_value()
        page.locator('#select-paper').select_option('yao-2312-10950-v2')
        assert page.locator('[data-figure]').count()==7
        headings=page.locator('[data-figure] .card-heading h3').all_text_contents()
        assert all(heading.startswith(f'Figure {number} ') for number,heading in enumerate(headings,2))
        assert page.locator('[data-figure] .card-heading q').count()==7
        coverage=page.locator('.paper-coverage')
        assert 'Figures 4–5' in coverage.inner_text()
        assert coverage.evaluate('node => !!(node.compareDocumentPosition(node.nextElementSibling) & Node.DOCUMENT_POSITION_FOLLOWING)')
        assert page.locator('.paper-heading a').first.get_attribute('href')=='https://arxiv.org/abs/2312.10950v2'
        cards=page.locator('[data-figure]')
        for i in range(cards.count()):
            card=cards.nth(i)
            assert card.locator('[data-group=paper]').is_checked()
            assert not card.locator('[data-group=additional]').is_checked()
            assert card.locator('tbody tr').count()>0
        assert cards.locator('.paper-star').count()==154
        assert cards.locator('.paper-markers :is(path,line,polyline)').count()==0
        assert cards.locator('.paper-star').evaluate_all("""stars => stars.every(star => {
          const group=star.parentNode;
          const curve=[...group.parentNode.querySelectorAll('.curve-group')]
            .find(curve => curve.dataset.curve===group.dataset.curve);
          return curve.dataset.visible==='true' &&
            star.getAttribute('fill')===curve.querySelector('.line').getAttribute('stroke') &&
            star.points.numberOfItems===10;
        })""")
        checks.append('Clickable Yao title opens seven separately named figures with paper reproductions on and additional curves off')

        card=page.locator('[data-figure=yao-fig-3]');other=page.locator('[data-figure=yao-fig-7]')
        original_rows=card.locator('tbody tr').count();other_rows=other.locator('tbody tr').count()
        original_axes=card.locator('.y-tick').all_text_contents()
        star=card.locator('.paper-star').first
        star.focus()
        assert 'Paper-reported point' in card.locator('figcaption').inner_text()
        matching_curve=star.evaluate('star => star.parentNode.dataset.curve')
        metric=card.get_by_role('combobox',name='Metric for plot',exact=False)
        metric.select_option('iterations')
        assert card.locator('.paper-star').count()==0
        metric.select_option('rate')
        card.locator(f'.curve-list input[data-curve="{matching_curve}"]').uncheck()
        assert card.locator('.paper-star').count()==28
        card.locator(f'.curve-list input[data-curve="{matching_curve}"]').check()
        assert card.locator('.paper-star').count()==35
        card.locator('[data-group=additional]').check()
        assert card.locator('tbody tr').count()>original_rows
        assert other.locator('tbody tr').count()==other_rows
        first_curve=card.locator('.curve-list input:checked').first.get_attribute('data-curve')
        card.locator(f'.curve-list input[data-curve="{first_curve}"]').uncheck()
        assert card.locator('[data-group=paper]').evaluate('(x)=>x.indeterminate')
        card.locator('[data-group=paper]').check()
        assert not card.locator('[data-group=paper]').evaluate('(x)=>x.indeterminate')
        card.locator('[data-group=additional]').uncheck()
        assert card.locator('tbody tr').count()==original_rows
        assert card.locator('.y-tick').all_text_contents()==original_axes
        checks.append('Per-figure group toggles, individual mixed state and automatic axes agree without changing other figures')

        with page.expect_download() as download:card.get_by_role('button',name='Download run settings',exact=True).click()
        path=output/'figure3-settings.json';download.value.save_as(path);receipt=json.loads(path.read_text())
        assert receipt['figure_label']=='Figure 3 "different BP iterations per round" · BPGD on B1'
        assert receipt['paper_id']=='yao-2312-10950-v2'
        assert all(s['paper_group']=='paper' for s in receipt['series'])
        assert sum(len(r['points']) for r in receipt['paper_references'])==35
        assert {r['curve_id'] for r in receipt['paper_references']}<={s['curve_id'] for s in receipt['series']}
        assert all(p.get('source_figure') in (None,'3') for s in receipt['series'] for p in s['points'])
        with page.expect_download() as download:card.get_by_role('button',name='Export visible table',exact=True).click()
        path=output/'figure3.csv';download.value.save_as(path)
        with path.open() as f:assert len(list(csv.reader(f)))-1==original_rows
        card.locator('[data-group=paper]').uncheck()
        assert card.locator('tbody tr').count()==0
        assert card.locator('.paper-star').count()==0
        assert card.get_by_role('button',name='Export visible table',exact=True).is_disabled()
        assert card.get_by_role('button',name='Download run settings',exact=True).is_disabled()
        card.locator('[data-group=paper]').check()
        checks.append('Stars share curve colors, appear only on rate plots, and follow visibility. Settings identify references separately and CSV rows remain measured results')

        page.locator('#select-paper').select_option('roffe-2005-07016-v2')
        card=page.locator('[data-figure=roffe-fig-3]')
        assert card.count()==1 and card.locator('[data-group=paper]').is_checked()
        assert card.locator('[data-select=input] option').count()==5
        assert card.locator('.paper-star').count()==109
        assert 'CS-60' in card.locator('.figure-note').inner_text()
        card.locator('[data-select=input]').select_option('toric9')
        assert 'toric9'==card.locator('[data-select=input]').input_value()
        assert card.locator('.paper-star').count()==25
        assert 'digitized from the published figure' in card.locator('.paper-star').first.get_attribute('aria-label')
        assert card.locator('tbody tr').count()>0
        assert all('X-only' in x for x in card.locator('tbody tr td:nth-child(2)').all_text_contents())
        without_code=json.loads(json.dumps(catalog))
        without_code['result_series']=[s for s in without_code['result_series'] if s['code_id']!='toric9']
        page.evaluate('c=>testRefreshCatalog(c)',without_code)
        assert card.locator('[data-select=input]').input_value()=='__figure__'
        assert card.locator('[data-group=paper]').is_checked()
        assert not card.locator('[data-group=additional]').is_checked()
        assert card.locator('.chart svg').count()==1
        page.evaluate('c=>testRefreshCatalog(c)',catalog)
        checks.append('Roffe Fig. 3 includes four labelled toric codes; canonical regular BP is default while CS10/OSD0 and tuning stay additional')

        page.locator('#select-paper').select_option('mackay-0304161-v3')
        card=page.locator('[data-figure=mackay-fig-15]')
        assert card.locator('.card-heading h3').inner_text().startswith('Figure 16 ')
        assert 'inferred' in card.locator('.figure-note').inner_text()
        assert card.locator('[data-group=paper]').is_disabled()
        assert card.locator('.paper-star').count()==5
        assert card.locator('.mackay-results tbody tr').count()>0
        assert card.locator('.mackay-results').evaluate('(n)=>!!(n.compareDocumentPosition(n.parentElement.querySelector("svg")) & Node.DOCUMENT_POSITION_FOLLOWING)')
        table=card.locator('.mackay-results table')
        assert table.evaluate('n => getComputedStyle(n).tableLayout')=='fixed'
        assert table.locator('tbody th').evaluate_all('cells => cells.some(cell => cell.scrollWidth>cell.clientWidth)')
        assert table.locator('th, td').evaluate_all('cells => cells.every(cell => cell.title===cell.textContent)')
        checks.append('Construction U cells clip long labels and expose their entire text on hover')
        page.locator('#select-paper').select_option('panteleev-2012-04068-v2')
        card=page.locator('[data-figure=lp1054-example-4]')
        assert 'no LER figure' in card.locator('.figure-note').inner_text()
        assert card.locator('[data-group=paper]').is_disabled()
        card.locator('[data-group=additional]').check();assert card.locator('tbody tr').count()>0
        assert card.locator('.paper-star').count()==0
        checks.append('MacKay inferred settings and LP Example 4 remain explicitly additional; no invented exact-reproduction figure')

        page.locator('#select-paper').select_option('priortilt-2611-13373-v1')
        figure=page.locator('[data-figure=priortilt-figure-1]')
        assert figure.locator('tbody tr').count()==39
        assert figure.locator('.paper-star').count()==39
        panels=figure.locator('.figure-panel')
        assert panels.locator('h4').all_text_contents()==[
            'BB144 [[144,12,12]] · 12 cycles', 'BB70 [[70,6,9]] · 9 cycles', 'GB102 [[102,22,9]] · 9 cycles',
        ]
        charts=[panel.bounding_box() for panel in panels.all()]
        assert all(abs(box['y']-charts[0]['y'])<1 for box in charts)
        assert all(a['x']+a['width']<=b['x'] for a,b in zip(charts,charts[1:]))
        assert [panel.locator('.point').count() for panel in panels.all()]==[15,12,12]
        assert [panel.locator('.paper-star').count() for panel in panels.all()]==[15,12,12]
        assert panels.nth(0).locator('.x-tick').all_text_contents()==['0.001','0.002','0.003','0.004','0.005']
        assert panels.nth(1).locator('.x-tick').all_text_contents()==['0.0005','0.0008','0.001','0.002']
        assert len(set(panels.locator('clipPath').evaluate_all('clips => clips.map(clip => clip.id)')))==3
        assert panels.locator('.curve-group').evaluate_all("""curves => curves.every(curve => curves
            .filter(other => other.dataset.decoder===curve.dataset.decoder)
            .every(other => other.querySelector('.line').getAttribute('stroke')===curve.querySelector('.line').getAttribute('stroke')))""")
        figure.locator('[data-select=input]').select_option('priortilt-bb70-memory-x')
        assert panels.count()==1 and panels.first.locator('.point').count()==12
        assert figure.locator('tbody tr').count()==12
        figure.locator('[data-select=input]').select_option('__figure__')
        assert panels.count()==3 and figure.locator('tbody tr').count()==39
        checks.append('PriorTilt Figure 1 uses three independently scaled plots in paper order with consistent decoder colors')
        table=figure.locator('.table-wrap table')
        assert table.evaluate('n => getComputedStyle(n).tableLayout')=='fixed'
        assert table.locator('tbody td').evaluate_all('cells => cells.every(cell => cell.title===cell.textContent)')
        assert table.locator('tbody td:first-child').evaluate_all('cells => cells.some(cell => cell.scrollWidth>cell.clientWidth)')
        columns=table.locator('thead th').all_text_contents()
        first=dict(zip(columns,table.locator('tbody tr').first.locator('td').all_text_contents()))
        assert first['Type I / II']=='X 2 / 17 · Z 2 / 14'
        split_column=columns.index('Type I / II')+1
        assert all(value.startswith('X ') and ' · Z ' in value for value in table.locator(f'tbody td:nth-child({split_column})').all_text_contents())
        assert first['Mean iterations / shot']=='X 9.4872 sweeps / Z 10.686 sweeps'
        assert first['Mean directed edge updates / shot']=='X 581980 / Z 655510'
        assert first['Time']=='X 4.234 ms / Z 4.6831 ms'
        assert 'decoder instrumentation' in figure.inner_text()
        checks.append('PriorTilt Figure 1 contains all cells within their columns and shows failure counts, work and timing separately for X and Z')
        prior=page.locator('[data-paper=priortilt-2611-13373-v1]')
        caption=prior.locator('[data-figure=priortilt-figure-1] .card-heading q').text_content()
        assert caption=='Logical error rates of PriorTilt, Relay-BP, and beam search decoders for the three benchmark codes.'
        assert 'Table 4' in prior.locator('.paper-coverage').inner_text()
        assert prior.locator('.paper-coverage').evaluate('node => !!(node.compareDocumentPosition(node.parentNode.querySelector("[data-figure]")) & Node.DOCUMENT_POSITION_FOLLOWING)')
        page.locator('#add-paper').click()
        page.locator('#select-additional-paper').select_option('relaybp-2506-01779-v2')
        assert page.locator('[data-figure=relay-priortilt-figure-1] tbody tr').count()==13
        assert page.locator('[data-figure=relay-priortilt-figure-1] .paper-star').count()==13
        assert page.locator('[data-figure=relay-priortilt-figure-1] .figure-panel').count()==3
        relay=page.locator('[data-paper=relaybp-2506-01779-v2]')
        assert relay.locator('.paper-heading h3').inner_text()=='Improved belief propagation is sufficient for real-time decoding of quantum memory'
        assert 'Figure 2' in relay.locator('.paper-coverage').inner_text()
        assert relay.locator('[data-figure=relay-priortilt-figure-1] q').text_content()==caption
        left,right=prior.bounding_box(),relay.bounding_box()
        assert abs(left['y']-right['y'])<1 and right['x']>=left['x']+left['width']
        assert abs(left['width']-right['width'])<1
        page.set_viewport_size({'width':390,'height':850})
        top,bottom=prior.bounding_box(),relay.bounding_box()
        assert abs(top['x']-bottom['x'])<1 and bottom['y']>=top['y']+top['height']
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        charts=[panel.bounding_box() for panel in panels.all()]
        assert all(abs(box['x']-charts[0]['x'])<1 for box in charts)
        assert all(a['y']+a['height']<=b['y'] for a,b in zip(charts,charts[1:]))
        page.set_viewport_size({'width':1500,'height':1100})
        page.locator('#add-paper').click()
        search=page.locator('#additional-paper-search input')
        search.fill('Beam search decoder')
        assert page.locator('#additional-paper-search [role=option]').all_text_contents() == [
            'Beam search decoder for quantum LDPC codes (2026)']
        search.press('ArrowDown');search.press('Enter')
        assert page.locator('[data-figure=beam-priortilt-figure-1] tbody tr').count()==13
        assert page.locator('[data-figure=beam-priortilt-figure-1] .paper-star').count()==13
        assert page.locator('[data-figure=beam-priortilt-figure-1] .figure-panel').count()==3
        assert page.locator('[data-paper=beamsearch-2512-07057-v2] h3').first.inner_text()=='Beam search decoder for quantum LDPC codes'
        page.locator('[data-paper=beamsearch-2512-07057-v2]').locator('.paper-heading button').click()
        assert page.locator('[data-figure=beam-priortilt-figure-1]').count()==0
        checks.append('Research paper titles, quoted source captions, coverage lists, side-by-side desktop panels, mobile stacking, and keyboard navigation')

        page.locator('#select-paper').select_option('')
        assert page.locator('[data-figure]').count()==0
        assert page.locator('[data-plot]').first.locator('[data-select=input]').input_value()==custom_input
        page.locator('#select-paper').select_option('yao-2312-10950-v2')
        # An actual new catalog member from an import defaults to Additional.
        extended=json.loads(json.dumps(catalog));source=next(s for s in extended['result_series'] if s['dataset_id']=='yao-vanilla-a5-b2' and s['code_id']=='a5')
        new=json.loads(json.dumps(source));new.update(series_id='paper-browser-import',decoder_id='paper-browser-import',dataset_id='paper-browser-import',source_decoder_id='new-policy')
        decoder=json.loads(json.dumps(next(d for d in extended['decoders'] if d['decoder_id']==source['decoder_id'])));decoder['decoder_id']='paper-browser-import'
        extended['datasets'].append({'dataset_id':'paper-browser-import','paper_id':'yao-2312-10950-v2','evidence_status':'canonical_adaptation'})
        extended['decoders'].append(decoder);extended['result_series'].append(new)
        page.evaluate('c=>testRefreshCatalog(c)',extended)
        card=page.locator('[data-figure=yao-fig-7]')
        assert not card.locator('[data-group=additional]').is_checked()
        assert card.locator('[data-group=paper]').is_checked()
        empty=json.loads(json.dumps(extended))
        for s in empty['result_series']:
            for point in s['points']:point['x']=.06
        page.evaluate('c=>testRefreshCatalog(c)',empty)
        assert page.locator('[data-figure]').count()==0
        assert set(page.locator('#select-paper option').evaluate_all('items => items.map(item => item.value)')) == {'', 'wursthorn-2026-asced'}
        assert page.locator('#build-code option').count()>1
        assert page.locator('[data-plot] tbody tr').count()==0
        checks.append('Custom plots survive switching; new imports stay additional; empty refresh removes stale paper/figure/input selections')
        page.set_viewport_size({'width':390,'height':850})
        page.evaluate('c=>testRefreshCatalog(c)',catalog)
        page.locator('#select-paper').select_option('yao-2312-10950-v2')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.screenshot(path=str(output/'mobile.png'),full_page=False)
        page.set_viewport_size({'width':1500,'height':1100})
        page.screenshot(path=str(output/'desktop.png'),full_page=False)
        checks.append('Paper options and separate figure cards fit mobile and desktop layouts')
        assert not errors,errors;browser.close()
    report={'checks':checks,'errors':errors,'simulations':0}
    (output/'verification.json').write_text(json.dumps(report,indent=2)+'\n');return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--url',default='http://127.0.0.1:8877/web/research/')
    args=parser.parse_args();print(json.dumps(verify(args.output,args.url),indent=2))
