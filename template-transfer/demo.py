# Synthetic input only. Run from an empty working directory.
from pptx import Presentation
from pathlib import Path
if any(Path(n).exists() for n in ('template.pptx','start.pptx')): raise FileExistsError('use an empty folder')
p=Presentation()
p.save('template.pptx')
for title,text in [('Signal (V)','A = 4, B = 3'),('Scope','One reading each')]:
    slide=p.slides.add_slide(p.slide_layouts[1])
    slide.shapes.title.text=title
    slide.placeholders[1].text=text
    slide.notes_slide.notes_text_frame.text='Read the original slide and verify units.'
if Path('plan.json').is_file() and __import__('json').loads(Path('plan.json').read_text(encoding='utf8'))['mode']=='transfer':
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    data=CategoryChartData()
    data.categories=['A','B']
    data.add_series('Signal',[4,3])
    frame=p.slides[0].shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Inches(4.5),Inches(2.5),Inches(4.8),Inches(3.2),data)
    frame.chart.value_axis.minimum_scale=2
    frame.chart.value_axis.maximum_scale=5
p.save('start.pptx')
