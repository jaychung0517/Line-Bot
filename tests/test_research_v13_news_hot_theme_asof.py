"""Offline synthetic regressions; never access external providers."""
from pathlib import Path
import csv
import json
import pytest

from research_backtest.v13_news_hot_theme_asof import (NewsEvidence, HistoricThemeMember, load_news,
    annual_catalog, hot_news_asof, research_theme_join)


def n(d='2023-07-12',id='N000',k='AI_SERVERS',type='market_interest'):
    return NewsEvidence(id,d,int(d[:4]),k,'中央社 CNA','AI news',
        'https://www.cna.com.tw/news/afe/202307120184.aspx',type,'AI server supply chain')


def sample_sessions():
    return ['2023-07-11','2023-07-12','2023-07-13','2023-07-14','2023-07-17',
            '2023-07-18']


def test_article_same_day_or_next_signal_cannot_be_used_as_tminus1_known():
    rows=[n()]
    x=hot_news_asof(rows,'2023-07-13',sample_sessions()[:3])
    assert x['themes']==()
    y=hot_news_asof(rows,'2023-07-14',sample_sessions()[:4])
    assert y['themes']==('AI_SERVERS',)
    assert y['tminus1']=='2023-07-13'


def test_future_and_expost_yearly_surveys_never_retrofill_previous_months():
    rows=[n('2023-07-12'),n('2024-12-31','N999','AI_SERVERS')]
    assert annual_catalog(rows)[2024]==['AI_SERVERS']
    x=hot_news_asof(rows,'2023-07-11',sample_sessions()[:1])
    assert x['themes']==()
    y=hot_news_asof(rows,'2023-07-18',sample_sessions())
    assert y['news_ids']==('N000',)


def test_news_expires_and_is_not_forced_for_entire_calendar_year():
    rows=[n('2023-07-12')]
    x=hot_news_asof(rows,'2023-12-05',['2023-12-01','2023-12-04','2023-12-05'],active_calendar_days=90)
    assert x['themes']==()


def test_negative_correction_not_treated_as_positive_hot_signal():
    x=hot_news_asof([n(type='negative_correction')],
                    '2023-07-14',sample_sessions()[:4])
    assert not x['themes']


def test_ticker_does_not_become_historical_theme_member_just_from_article():
    rows=[n()]
    x=research_theme_join(code='3231',theme_id='AI_SERVERS',
                          signal_date='2023-07-14',market_sessions=sample_sessions()[:4],
                          news=rows,membership=[])
    assert x['status']=='UNKNOWN_NO_VERIFIED_HISTORIC_MEMBER_INTERVAL'


def test_explicit_externally_proven_pit_member_is_still_not_formal_alpha():
    m=HistoricThemeMember(code='3231',theme_id='AI_SERVERS',
        valid_from='2023-01-01',valid_until='2023-12-31',
        published_on='2023-04-01',source_url='https://example.org/historic',
        source_sha256='a'*64,independently_verified=True,
        ordinary_share_pit_verified=True)
    x=research_theme_join(code='3231',theme_id='AI_SERVERS',
        signal_date='2023-07-14',market_sessions=sample_sessions()[:4],
        news=[n()],membership=[m])
    assert x['status']=='EXPLORATORY_NEWS_AND_MEMBER_ASOF_JOIN'
    assert not x['long_term_alpha_verified']
    assert not x['realized_net_percent_verified']


def test_future_membership_cannot_be_backfilled():
    m=HistoricThemeMember(code='3231',theme_id='AI_SERVERS',
        valid_from='2023-01-01',valid_until='2023-12-31',
        published_on='2024-02-01',source_url='https://example.org/historic',
        source_sha256='a'*64,independently_verified=True,
        ordinary_share_pit_verified=True)
    x=research_theme_join(code='3231',theme_id='AI_SERVERS',
        signal_date='2023-07-14',market_sessions=sample_sessions()[:4],
        news=[n()],membership=[m])
    assert x['status']=='UNKNOWN_NO_VERIFIED_HISTORIC_MEMBER_INTERVAL'


def test_fail_closed_incomplete_calendar_and_future_trade_sessions():
    rows=[n()]
    assert hot_news_asof(rows,'2023-07-13',['2023-07-13'])['status']=='UNKNOWN_PRIOR_SESSION'
    assert hot_news_asof(rows,'2023-07-14',['2023-07-14','2023-07-13'])['status']=='UNKNOWN_SESSION_CALENDAR'
    with pytest.raises(ValueError,match='future'):
        hot_news_asof(rows,'2023-07-13',sample_sessions())


def test_reference_catalog_is_fully_dated_and_explicitly_research_only():
    path=Path(__file__).parents[1] / 'research_backtest' / 'data' / 'v13_news_hot_industry_2016_2026_evidence.csv'
    news=load_news(path)
    assert len(news)>=22
    assert list(annual_catalog(news))==list(range(2016,2027))
    assert all(x.source_url.startswith('https://www.cna.com.tw/') for x in news)
    assert not hot_news_asof(news,'2016-04-06',['2016-04-05','2016-04-06'])['themes']