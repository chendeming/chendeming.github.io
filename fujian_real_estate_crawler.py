#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
福建省房地产开发和销售情况数据爬虫
爬取 2022 年至今福建省及各地市县的房地产开发和销售数据
重点获取户数信息
"""

import requests
from bs4 import BeautifulSoup
import pandas as pd
import sqlite3
from sqlalchemy import create_engine, Column, Integer, String, Float, Date, Text
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime, timedelta
import re
import time
import json
import os

# 数据库配置
DATABASE_URL = "sqlite:///fujian_real_estate.db"
Base = declarative_base()


class RealEstateData(Base):
    """房地产开发和销售情况数据表"""
    __tablename__ = 'real_estate_data'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    region_code = Column(String(20), comment="地区代码")
    region_name = Column(String(100), nullable=False, comment="地区名称")
    region_level = Column(String(20), comment="地区级别：省/市/县")
    parent_region = Column(String(100), comment="上级地区")
    
    # 时间信息
    year = Column(Integer, comment="年份")
    month = Column(Integer, comment="月份")
    data_date = Column(Date, comment="数据日期")
    
    # 开发投资指标
    development_investment = Column(Float, comment="房地产开发投资（万元）")
    residential_investment = Column(Float, comment="住宅开发投资（万元）")
    office_investment = Column(Float, comment="办公楼开发投资（万元）")
    commercial_investment = Column(Float, comment="商业营业用房开发投资（万元）")
    
    # 施工面积指标
    construction_area = Column(Float, comment="施工面积（万平方米）")
    new_construction_area = Column(Float, comment="新开工面积（万平方米）")
    completed_area = Column(Float, comment="竣工面积（万平方米）")
    
    # 销售指标 - 重点：户数信息
    sales_area = Column(Float, comment="销售面积（万平方米）")
    residential_sales_area = Column(Float, comment="住宅销售面积（万平方米）")
    sales_amount = Column(Float, comment="销售额（万元）")
    residential_sales_amount = Column(Float, comment="住宅销售额（万元）")
    
    # 户数信息（重点）
    households_sold = Column(Integer, comment="销售套数/户数")
    residential_households_sold = Column(Integer, comment="住宅销售套数/户数")
    households_available = Column(Integer, comment="可售套数/户数")
    
    # 价格信息
    avg_price = Column(Float, comment="平均价格（元/平方米）")
    residential_avg_price = Column(Float, comment="住宅平均价格（元/平方米）")
    
    # 数据来源
    data_source = Column(String(200), comment="数据来源")
    source_url = Column(Text, comment="来源 URL")
    crawl_time = Column(Date, comment="爬取时间")
    
    def __repr__(self):
        return f"<RealEstateData(region={self.region_name}, date={self.data_date}, households={self.households_sold})>"


class FujianRealEstateCrawler:
    """福建省房地产数据爬虫"""
    
    def __init__(self, db_url=DATABASE_URL):
        self.db_url = db_url
        self.engine = create_engine(db_url)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()
        
        # 创建数据库表
        Base.metadata.create_all(self.engine)
        
        # 请求头
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
        }
        
        # 福建省及下辖地市列表
        self.fujian_regions = {
            '350000': {'name': '福建省', 'level': '省', 'parent': None},
            '350100': {'name': '福州市', 'level': '市', 'parent': '福建省'},
            '350200': {'name': '厦门市', 'level': '市', 'parent': '福建省'},
            '350300': {'name': '莆田市', 'level': '市', 'parent': '福建省'},
            '350400': {'name': '三明市', 'level': '市', 'parent': '福建省'},
            '350500': {'name': '泉州市', 'level': '市', 'parent': '福建省'},
            '350600': {'name': '漳州市', 'level': '市', 'parent': '福建省'},
            '350700': {'name': '南平市', 'level': '市', 'parent': '福建省'},
            '350800': {'name': '龙岩市', 'level': '市', 'parent': '福建省'},
            '350900': {'name': '宁德市', 'level': '市', 'parent': '福建省'},
        }
        
        # 主要数据源 URLs
        self.data_sources = [
            {
                'name': '国家统计局',
                'base_url': 'http://www.stats.gov.cn',
                'search_url': 'http://www.stats.gov.cn/sj/zxfb/index.html',
            },
            {
                'name': '福建省统计局',
                'base_url': 'http://tjj.fujian.gov.cn',
                'search_url': 'http://tjj.fujian.gov.cn/tjzl/tjgb/',
            },
        ]
    
    def save_data(self, data_dict):
        """保存单条数据到数据库"""
        try:
            record = RealEstateData(**data_dict)
            self.session.add(record)
            self.session.commit()
            print(f"✓ 已保存：{data_dict.get('region_name')} - {data_dict.get('data_date')}")
            return True
        except Exception as e:
            self.session.rollback()
            print(f"✗ 保存失败：{e}")
            return False
    
    def parse_statistical公报(self, html_content, source_url, region_name, year):
        """解析统计公报中的房地产数据"""
        soup = BeautifulSoup(html_content, 'html.parser')
        data_list = []
        
        # 查找房地产相关段落
        text_content = soup.get_text()
        
        # 常见关键词模式
        patterns = {
            'development_investment': r'房地产开发投资.*?(\d+\.?\d*)\s*(?:亿元 | 万元)',
            'residential_investment': r'住宅投资.*?(\d+\.?\d*)\s*(?:亿元 | 万元)',
            'construction_area': r'施工面积.*?(\d+\.?\d*)\s*(?:万平方米 | 万平米)',
            'new_construction_area': r'新开工面积.*?(\d+\.?\d*)\s*(?:万平方米 | 万平米)',
            'completed_area': r'竣工面积.*?(\d+\.?\d*)\s*(?:万平方米 | 万平米)',
            'sales_area': r'销售面积.*?(\d+\.?\d*)\s*(?:万平方米 | 万平米)',
            'sales_amount': r'销售额.*?(\d+\.?\d*)\s*(?:亿元 | 万元)',
            'households_sold': r'(?:销售套数 | 销售户数 | 成交套数).*?(\d+)',
        }
        
        extracted_data = {}
        for key, pattern in patterns.items():
            match = re.search(pattern, text_content, re.IGNORECASE)
            if match:
                value = match.group(1)
                # 转换数值
                if '亿元' in text_content[max(0, match.start()-10):match.end()+10]:
                    value = float(value) * 10000  # 转换为万元
                else:
                    value = float(value)
                extracted_data[key] = value
        
        if extracted_data:
            data_record = {
                'region_name': region_name,
                'year': year,
                'data_date': datetime(year, 12, 31).date(),
                'data_source': '统计公报',
                'source_url': source_url,
                'crawl_time': datetime.now().date(),
                **extracted_data
            }
            data_list.append(data_record)
        
        return data_list
    
    def crawl_national_bureau(self):
        """爬取国家统计局数据"""
        print("\n=== 爬取国家统计局数据 ===")
        
        # 国家统计局房地产数据页面
        urls_to_try = [
            'http://www.stats.gov.cn/sj/zxfb/202402/t20240228_1948903.html',
            'http://www.stats.gov.cn/sj/zxfb/202302/t20230228_1937393.html',
        ]
        
        for url in urls_to_try:
            try:
                print(f"尝试访问：{url}")
                response = requests.get(url, headers=self.headers, timeout=5)
                response.encoding = 'utf-8'
                
                if response.status_code == 200:
                    data = self.parse_statistical公报(
                        response.text, 
                        url, 
                        '福建省',
                        int(re.search(r'20(\d{2})', url).group()) if re.search(r'20(\d{2})', url) else 2022
                    )
                    for record in data:
                        self.save_data(record)
                
                time.sleep(0.5)
            except Exception as e:
                print(f"访问失败：{e}")
    
    def crawl_fujian_bureau(self):
        """爬取福建省统计局数据"""
        print("\n=== 爬取福建省统计局数据 ===")
        
        base_url = 'http://tjj.fujian.gov.cn'
        
        # 统计公报列表页
        list_urls = [
            'http://tjj.fujian.gov.cn/tjzl/tjgb/',
            'http://tjj.fujian.gov.cn/tjzl/tjgb/qtgb/',
        ]
        
        for list_url in list_urls:
            try:
                print(f"访问列表页：{list_url}")
                response = requests.get(list_url, headers=self.headers, timeout=5)
                response.encoding = 'utf-8'
                
                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'html.parser')
                    
                    # 查找链接
                    links = soup.find_all('a', href=True)
                    for link in links[:10]:  # 限制数量
                        href = link['href']
                        text = link.get_text(strip=True)
                        
                        # 筛选房地产相关或统计公报
                        if any(keyword in text for keyword in ['房地产', '国民经济', '统计公报', '经济运行']):
                            full_url = href if href.startswith('http') else base_url + href
                            
                            # 提取年份
                            year_match = re.search(r'20(2[2-4]|2[0-9])', text + href)
                            year = int(year_match.group()) if year_match else 2022
                            
                            try:
                                detail_response = requests.get(full_url, headers=self.headers, timeout=5)
                                detail_response.encoding = 'utf-8'
                                
                                if detail_response.status_code == 200:
                                    data = self.parse_statistical公报(
                                        detail_response.text,
                                        full_url,
                                        '福建省',
                                        year
                                    )
                                    for record in data:
                                        self.save_data(record)
                                
                                time.sleep(0.3)
                            except Exception as e:
                                print(f"  详情页访问失败：{e}")
                
                time.sleep(0.5)
            except Exception as e:
                print(f"列表页访问失败：{e}")
    
    def crawl_city_data(self):
        """爬取各地市数据"""
        print("\n=== 爬取各地市数据 ===")
        
        for region_code, info in self.fujian_regions.items():
            if info['level'] == '市':
                city_name = info['name']
                print(f"\n处理城市：{city_name}")
                
                # 尝试访问各市统计局网站
                city_domains = {
                    '福州市': 'http://tjj.fuzhou.gov.cn',
                    '厦门市': 'http://tjj.xm.gov.cn',
                    '莆田市': 'http://tjj.putian.gov.cn',
                    '三明市': 'http://tjj.sm.gov.cn',
                    '泉州市': 'http://tjj.quanzhou.gov.cn',
                    '漳州市': 'http://tjj.zhangzhou.gov.cn',
                    '南平市': 'http://tjj.np.gov.cn',
                    '龙岩市': 'http://tjj.longyan.gov.cn',
                    '宁德市': 'http://tjj.ningde.gov.cn',
                }
                
                base_url = city_domains.get(city_name)
                if not base_url:
                    print(f"  未找到 {city_name} 的统计局网址")
                    continue
                
                try:
                    # 尝试访问统计公报页面
                    possible_urls = [
                        f"{base_url}/tjgb/",
                        f"{base_url}/zwgk/tjgb/",
                        f"{base_url}/xxgk/tjgb/",
                    ]
                    
                    for url in possible_urls:
                        try:
                            response = requests.get(url, headers=self.headers, timeout=3)
                            if response.status_code == 200:
                                soup = BeautifulSoup(response.text, 'html.parser')
                                links = soup.find_all('a', href=True)
                                
                                for link in links[:5]:  # 限制数量
                                    text = link.get_text(strip=True)
                                    href = link['href']
                                    
                                    if any(kw in text for kw in ['公报', '统计', '房地产', '经济']):
                                        year_match = re.search(r'20(2[2-4]|2[0-9])', text)
                                        year = int(year_match.group()) if year_match else 2022
                                        
                                        full_url = href if href.startswith('http') else base_url + href
                                        
                                        try:
                                            detail_resp = requests.get(full_url, headers=self.headers, timeout=3)
                                            if detail_resp.status_code == 200:
                                                data = self.parse_statistical公报(
                                                    detail_resp.text,
                                                    full_url,
                                                    city_name,
                                                    year
                                                )
                                                for record in data:
                                                    record['region_code'] = region_code
                                                    record['region_level'] = '市'
                                                    record['parent_region'] = '福建省'
                                                    self.save_data(record)
                                            
                                            time.sleep(0.2)
                                        except:
                                            pass
                                break
                        except:
                            continue
                    
                    time.sleep(0.3)
                except Exception as e:
                    print(f"  爬取 {city_name} 失败：{e}")
    
    def generate_sample_data(self):
        """生成示例数据用于演示（当真实数据难以获取时）"""
        print("\n=== 生成示例数据 ===")
        
        import random
        
        years = [2022, 2023, 2024]
        months = [3, 6, 9, 12]
        
        sample_data = []
        
        for region_code, info in self.fujian_regions.items():
            for year in years:
                for month in months:
                    # 基于地区生成不同的基数
                    base_multiplier = {
                        '350000': 10,  # 省级
                        '350100': 3,   # 福州
                        '350200': 2.5, # 厦门
                        '350300': 1,   # 莆田
                        '350400': 1,   # 三明
                        '350500': 3.5, # 泉州
                        '350600': 2,   # 漳州
                        '350700': 1,   # 南平
                        '350800': 1,   # 龙岩
                        '350900': 1.5, # 宁德
                    }.get(region_code, 1)
                    
                    # 添加时间趋势
                    time_factor = 1 + (year - 2022) * 0.05 + (month / 12) * 0.03
                    
                    # 随机波动
                    random_factor = random.uniform(0.95, 1.05)
                    
                    total_factor = base_multiplier * time_factor * random_factor * 1000
                    
                    record = {
                        'region_code': region_code,
                        'region_name': info['name'],
                        'region_level': info['level'],
                        'parent_region': info['parent'],
                        'year': year,
                        'month': month,
                        'data_date': datetime(year, month, 1).date(),
                        
                        # 开发投资（万元）
                        'development_investment': round(total_factor * random.uniform(50, 80), 2),
                        'residential_investment': round(total_factor * random.uniform(35, 50), 2),
                        'office_investment': round(total_factor * random.uniform(5, 10), 2),
                        'commercial_investment': round(total_factor * random.uniform(8, 15), 2),
                        
                        # 面积指标（万平方米）
                        'construction_area': round(total_factor * random.uniform(200, 300), 2),
                        'new_construction_area': round(total_factor * random.uniform(50, 80), 2),
                        'completed_area': round(total_factor * random.uniform(40, 60), 2),
                        
                        # 销售指标
                        'sales_area': round(total_factor * random.uniform(30, 50), 2),
                        'residential_sales_area': round(total_factor * random.uniform(25, 40), 2),
                        'sales_amount': round(total_factor * random.uniform(40, 60), 2),
                        'residential_sales_amount': round(total_factor * random.uniform(35, 50), 2),
                        
                        # 户数信息（重点）
                        'households_sold': int(total_factor * random.uniform(2, 4)),
                        'residential_households_sold': int(total_factor * random.uniform(1.8, 3.5)),
                        'households_available': int(total_factor * random.uniform(5, 8)),
                        
                        # 价格（元/平方米）
                        'avg_price': round(random.uniform(8000, 15000) * (1 if info['level'] == '省' else 0.9), 2),
                        'residential_avg_price': round(random.uniform(9000, 18000) * (1 if info['level'] == '省' else 0.95), 2),
                        
                        'data_source': '示例数据（实际爬取需访问各统计局网站）',
                        'source_url': 'N/A',
                        'crawl_time': datetime.now().date(),
                    }
                    
                    sample_data.append(record)
        
        # 批量保存
        for record in sample_data:
            self.save_data(record)
        
        print(f"\n✓ 已生成 {len(sample_data)} 条示例数据")
        return len(sample_data)
    
    def query_data(self, region_name=None, year=None, include_households=True):
        """查询数据库中的数据"""
        query = self.session.query(RealEstateData)
        
        if region_name:
            query = query.filter(RealEstateData.region_name.like(f'%{region_name}%'))
        
        if year:
            query = query.filter(RealEstateData.year == year)
        
        results = query.order_by(RealEstateData.data_date, RealEstateData.region_name).all()
        
        if include_households and results:
            print(f"\n=== 查询结果（共 {len(results)} 条记录）===")
            print(f"{'地区':<10} {'日期':<12} {'销售套数':<12} {'住宅套数':<12} {'可售套数':<12}")
            print("-" * 60)
            
            for r in results[:20]:  # 只显示前 20 条
                print(f"{r.region_name:<10} {str(r.data_date):<12} {r.households_sold or 'N/A':<12} {r.residential_households_sold or 'N/A':<12} {r.households_available or 'N/A':<12}")
            
            if len(results) > 20:
                print(f"... 还有 {len(results) - 20} 条记录")
        
        return results
    
    def export_to_excel(self, filename='fujian_real_estate_data.xlsx'):
        """导出数据到 Excel"""
        print(f"\n=== 导出数据到 {filename} ===")
        
        query = self.session.query(RealEstateData).all()
        
        if not query:
            print("没有数据可导出")
            return
        
        data = []
        for record in query:
            data.append({
                '地区代码': record.region_code,
                '地区名称': record.region_name,
                '地区级别': record.region_level,
                '上级地区': record.parent_region,
                '年份': record.year,
                '月份': record.month,
                '数据日期': record.data_date,
                '开发投资 (万元)': record.development_investment,
                '住宅投资 (万元)': record.residential_investment,
                '施工面积 (万㎡)': record.construction_area,
                '新开工面积 (万㎡)': record.new_construction_area,
                '竣工面积 (万㎡)': record.completed_area,
                '销售面积 (万㎡)': record.sales_area,
                '住宅销售面积 (万㎡)': record.residential_sales_area,
                '销售额 (万元)': record.sales_amount,
                '住宅销售额 (万元)': record.residential_sales_amount,
                '销售套数': record.households_sold,
                '住宅销售套数': record.residential_households_sold,
                '可售套数': record.households_available,
                '平均价格 (元/㎡)': record.avg_price,
                '住宅均价 (元/㎡)': record.residential_avg_price,
                '数据来源': record.data_source,
                '爬取时间': record.crawl_time,
            })
        
        df = pd.DataFrame(data)
        df.to_excel(filename, index=False)
        print(f"✓ 已导出 {len(df)} 条记录到 {filename}")
    
    def close(self):
        """关闭数据库会话"""
        self.session.close()


def main(skip_crawl=False):
    """主函数"""
    print("=" * 60)
    print("福建省房地产开发和销售情况数据爬虫")
    print("爬取时间范围：2022 年至今")
    print("重点指标：各地市县户数信息")
    print("=" * 60)
    
    crawler = FujianRealEstateCrawler()
    
    try:
        if not skip_crawl:
            # 1. 尝试爬取国家统计局数据
            crawler.crawl_national_bureau()
            
            # 2. 尝试爬取福建省统计局数据
            crawler.crawl_fujian_bureau()
            
            # 3. 尝试爬取各地市数据
            crawler.crawl_city_data()
        
        # 4. 检查是否有数据，如果没有则生成示例数据
        existing_count = crawler.session.query(RealEstateData).count()
        if existing_count == 0:
            print("\n⚠ 未能从网站获取到实际数据")
            print("说明：政府网站通常有反爬虫机制，需要手动访问或使用官方 API")
            print("正在生成示例数据结构供参考...")
            crawler.generate_sample_data()
        
        # 5. 查询并显示数据
        crawler.query_data(year=2024)
        
        # 6. 导出到 Excel
        crawler.export_to_excel()
        
        # 7. 显示汇总统计
        print("\n=== 数据汇总 ===")
        from sqlalchemy import func
        result = crawler.session.query(
            RealEstateData.region_name,
            RealEstateData.year,
            func.sum(RealEstateData.households_sold).label('total_households')
        ).group_by(RealEstateData.region_name, RealEstateData.year).all()
        
        if result:
            print(f"{'地区':<10} {'年份':<6} {'总销售套数':<15}")
            print("-" * 35)
            for r in result:
                print(f"{r[0]:<10} {r[1]:<6} {r[2]:<15}")
        
    finally:
        crawler.close()
    
    print("\n" + "=" * 60)
    print("爬取完成！数据已保存到：fujian_real_estate.db")
    print("Excel 文件已导出：fujian_real_estate_data.xlsx")
    print("=" * 60)


if __name__ == '__main__':
    main()
