from app.database import Base, engine, SessionLocal
from app.models import IntelligenceEvent, Competitor
from sqlalchemy import select

Base.metadata.create_all(bind=engine)
samples = [
("IT and Software","Microsoft","AI product update","Microsoft announces new enterprise AI capabilities","Illustrative synthetic event for demo only. Replace with a verified source before treating as fact.","https://example.com/sample/microsoft-ai","SAMPLE DATA"),
("Automobile","Tata Motors","EV strategy","Tata Motors expands its electric mobility roadmap","Illustrative synthetic event for demo only. This record is fictional and not a real announcement.","https://example.com/sample/tata-ev","SAMPLE DATA"),
("Banking and Finance","HDFC Bank","Digital banking","HDFC Bank explores improvements to digital banking services","Illustrative synthetic event for demo only. This record is fictional and not a real announcement.","https://example.com/sample/hdfc-digital","SAMPLE DATA"),
("Retail and E-commerce","Amazon","Retail operations","Amazon tests a new customer delivery experience","Illustrative synthetic event for demo only. This record is fictional and not a real announcement.","https://example.com/sample/amazon-delivery","SAMPLE DATA"),
("Telecommunications","Airtel","Network expansion","Airtel evaluates further network capacity expansion","Illustrative synthetic event for demo only. This record is fictional and not a real announcement.","https://example.com/sample/airtel-network","SAMPLE DATA"),
]
with SessionLocal() as db:
    for industry,name,etype,title,summary,url,source in samples:
        c = db.scalar(select(Competitor).where(Competitor.industry==industry, Competitor.name==name))
        if not c:
            c = Competitor(industry=industry,name=name,website="")
            db.add(c); db.commit(); db.refresh(c)
        if not db.scalar(select(IntelligenceEvent).where(IntelligenceEvent.source_url==url)):
            db.add(IntelligenceEvent(competitor_id=c.id,industry=industry,competitor_name=name,
                event_type=etype,title=title,summary=summary,source_url=url,source_name=source,
                published_at="Sample date",is_sample=True,memory_status="sample_not_sent"))
    db.commit()
print("Sample data loaded. All five records are clearly labelled synthetic.")
