"""Chạy python benchmark_dq.py với Python 3.9+. Chỉ sử dụng SQLite trong bộ nhớ."""
import sqlite3

BASE = """
CREATE TABLE orders(order_id INTEGER,customer_id INTEGER,status TEXT,amount INTEGER,discount INTEGER,created_at TEXT,updated_at TEXT);
INSERT INTO orders VALUES(1,7,'CONFIRMED',500,10,'2026-12-24 08:00','2026-12-24 10:00');
CREATE TABLE customers(customer_id INTEGER,email TEXT);
INSERT INTO customers VALUES(7,'a@b.vn');
CREATE TABLE source_orders(order_id INTEGER PRIMARY KEY,customer_id INTEGER,amount INTEGER);
INSERT INTO source_orders VALUES(1,7,500);
CREATE TABLE batch(expected INTEGER, due TEXT,finished TEXT);
INSERT INTO batch VALUES(1,'2026-12-24 12:00','2026-12-24 12:00');
"""
# Mỗi truy vấn trả một dòng cho mỗi đơn vị vi phạm.
RULES = """
COM|Mã khách hàng bắt buộc|Đơn CONFIRMED thiếu customer_id.|SQL|Đổi sang DRAFT, mã NULL được phép.|UPDATE orders SET customer_id=NULL|SELECT * FROM orders WHERE status='CONFIRMED' AND customer_id IS NULL
COM|Khóa đơn hàng|Mỗi dòng orders phải có order_id.|NN|Giá trị 0 vẫn có mặt.|UPDATE orders SET order_id=NULL|SELECT * FROM orders WHERE order_id IS NULL
COM|Đủ đơn từ nguồn|Đếm khóa source_orders thiếu ở orders trong cùng kỳ.|SQL|Thay khóa 1 bằng 2 vẫn thiếu 1 dù số dòng bằng nhau.|DELETE FROM orders|SELECT * FROM source_orders s WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.order_id=s.order_id)
ACC|Đúng số tiền|Đơn ghép theo order_id có amount khác nguồn, kể cả thiếu một phía. So theo đồng.|SQL|Chênh 1 đồng là lỗi.|UPDATE orders SET amount=501|SELECT o.* FROM orders o JOIN source_orders s USING(order_id) WHERE o.amount IS NOT s.amount
ACC|Đúng khách hàng|Đơn đã ghép có customer_id khác nguồn chuẩn.|SQL|Mã 8 tồn tại vẫn sai nếu nguồn ghi 7.|INSERT INTO customers VALUES(8,NULL); UPDATE orders SET customer_id=8|SELECT o.* FROM orders o JOIN source_orders s USING(order_id) WHERE o.customer_id IS NOT s.customer_id
ACC|Đơn có thật|Mỗi dòng orders có khóa khác NULL phải có bằng chứng tại nguồn đầy đủ.|SQL|Nguồn chưa chốt thì hoãn đối soát.|UPDATE orders SET order_id=2|SELECT * FROM orders o WHERE order_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM source_orders s WHERE s.order_id=o.order_id)
CON|Tham chiếu khách hàng|Mỗi customer_id khác NULL ở orders phải tồn tại trong customers.|SQL|NULL do COM-001 xử lý khi áp dụng.|DELETE FROM customers|SELECT * FROM orders o WHERE customer_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM customers c WHERE c.customer_id=o.customer_id)
CON|Trình tự thời gian|Đếm đơn có updated_at trước created_at khi đủ hai mốc.|SQL|Hai mốc bằng nhau đạt.|UPDATE orders SET updated_at='2026-12-24 07:59'|SELECT * FROM orders WHERE updated_at<created_at
CON|Giảm giá hợp lý|Đơn có đủ số tiền và giảm giá phải thỏa discount ≤ amount.|SQL|Giảm đúng 500 trên 500 đạt.|UPDATE orders SET discount=501|SELECT * FROM orders WHERE discount>amount
VAL|Mẫu email|Email khác NULL phải khớp mẫu tối thiểu ở dưới.|RE|Chuỗi rỗng lỗi, NULL bỏ qua.|UPDATE customers SET email='a@b'|SELECT * FROM customers WHERE email IS NOT NULL AND email NOT REGEXP '^[^@ ]+@[^@ ]+[.][^@ ]+$'
VAL|Kiểu dữ liệu|Cột orders.amount phải được khai báo INTEGER trong SQLite. Đếm một lỗi nếu thiếu hoặc sai kiểu.|SQL|Chuỗi '500' ở cột TEXT vẫn sai kiểu khai báo.|ALTER TABLE orders RENAME COLUMN amount TO old_amount; ALTER TABLE orders ADD COLUMN amount TEXT; UPDATE orders SET amount='500'|SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM pragma_table_info('orders') WHERE name='amount' AND upper(type)='INTEGER')
VAL|Khoảng tiền|Đếm đơn có amount ngoài [0, 1000000] đồng, bỏ qua NULL.|RG|Cả 0 và 1000000 đều đạt.|UPDATE orders SET amount=-1|SELECT * FROM orders WHERE amount NOT BETWEEN 0 AND 1000000
UNI|Khóa đơn duy nhất|Đếm nhóm order_id khác NULL xuất hiện nhiều lần.|SQL|Ba dòng cùng khóa chỉ tính một nhóm.|INSERT INTO orders SELECT * FROM orders|SELECT order_id FROM orders WHERE order_id IS NOT NULL GROUP BY order_id HAVING count(*)>1
UNI|Khóa khách hàng|Đếm nhóm customer_id lặp ở customers. Thử mẫu có sẵn khi khóa không NULL.|UQ|Hai mã khác nhau cùng email vẫn đạt.|INSERT INTO customers VALUES(7,NULL)|SELECT customer_id FROM customers WHERE customer_id IS NOT NULL GROUP BY customer_id HAVING count(*)>1
UNI|Khóa ghép|Mỗi cặp order_id và line_no có giá trị chỉ xuất hiện một lần ở lines.|SQL|Cùng line_no ở hai đơn khác nhau đạt.|INSERT INTO lines VALUES(1,1)|SELECT order_id,line_no FROM lines WHERE order_id IS NOT NULL AND line_no IS NOT NULL GROUP BY order_id,line_no HAVING count(*)>1
TIM|Độ mới của đơn|Khi expected = 1, báo một lỗi nếu thiếu MAX(updated_at) hoặc mốc này trước 10 giờ ngày kiểm tra.|SQL|10 giờ đạt, 09 giờ 59 lỗi. expected = 0 thì không áp dụng.|UPDATE orders SET updated_at='2026-12-24 09:59'|SELECT * FROM batch WHERE expected=1 AND COALESCE((SELECT max(updated_at) FROM orders),'')<'2026-12-24 10:00'
TIM|Thời hạn nạp|Kỳ phải nạp đã đến hạn nhưng thiếu finished hoặc hoàn tất sau due.|SQL|Hoàn tất đúng hạn đạt.|UPDATE batch SET finished=NULL|SELECT * FROM batch WHERE expected=1 AND due<='2026-12-24 12:00' AND (finished IS NULL OR finished>due)
TIM|Mốc tương lai|Đếm đơn có updated_at sau thời điểm kiểm tra.|SQL|Đúng 12 giờ đạt.|UPDATE orders SET updated_at='2026-12-24 12:01'|SELECT * FROM orders WHERE updated_at>'2026-12-24 12:00'
""".strip().splitlines()
BASE += "CREATE TABLE lines(order_id INTEGER,line_no INTEGER); INSERT INTO lines VALUES(1,1);"
import re
from collections import Counter
seq = Counter()
cases = {}
for row in RULES:
    dim, *fields = row.split('|')
    seq[dim] += 1
    cases[f'DQ-{dim}-{seq[dim]:03}'] = fields


def run(key, change=''):
    db = sqlite3.connect(':memory:')
    try:
        db.create_function('regexp', 2, lambda pattern, value: bool(re.fullmatch(pattern, value or '')))
        db.executescript(BASE)
        db.executescript(change)
        if key in ('DQ-TIM-001', 'DQ-TIM-002') and not db.execute('SELECT expected FROM batch').fetchone()[0]:
            return 'NOT_APPLICABLE'
        return len(db.execute(cases[key][-1]).fetchall())
    finally:
        db.close()


if __name__ == '__main__':
    for key, (_, _, _, _, change, query) in cases.items():
        result = (run(key), run(key, change))
        print(key, result)
        if result != (0, 1):
            raise ValueError(key)
    if run('DQ-TIM-001', 'UPDATE batch SET expected=0') != 'NOT_APPLICABLE':
        raise ValueError('TIM-001')
    print('36/36 PASS + 1 NOT_APPLICABLE')
