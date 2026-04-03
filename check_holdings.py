from database import get_connection

con = get_connection()

# TMF 594주 매도 다시 추가 (올바른 수량)
# 매수 부족분 452.22주를 평균단가로 보정 매수 추가
con.execute("""
    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
    VALUES ('2026-03-11', 'TMF', 'SELL', 594.0, 39.5089, ?, '메리츠 전량 매도')
""", (594.0 * 39.5089 * 1450.80,))

# 부족한 매수분 보정 (594 - 141.78 = 452.22주, 평균단가 $44.58 추정)
con.execute("""
    INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo)
    VALUES ('2024-01-01', 'TMF', 'BUY', 452.22, 44.58, ?, '메리츠 이전분 보정')
""", (452.22 * 44.58 * 1350.0,))

con.commit()
con.close()
print("TMF 보정 완료")