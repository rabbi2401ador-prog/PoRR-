PoRR Division Department Checklist UI Update v1.0.1

পরিবর্তন:
1. Division Create/Edit পেজে Department আর বড় multi-select list হিসেবে থাকবে না।
2. Department checkbox checklist হিসেবে দেখা যাবে।
3. Department search box দিয়ে নাম বা code লিখে খুঁজে নেওয়া যাবে।
4. Create করার সময় checkbox tick করে Save করলে Division-এর সঙ্গে Department map হবে।
5. Edit করার সময় বর্তমানে mapped Department-গুলো আগে থেকেই checked থাকবে।
6. নতুন Department tick করলে যুক্ত হবে; uncheck করলে ওই Division থেকে unmapped হবে।
7. অন্য Division-এ বর্তমানে mapped Department এই তালিকায় selectable হবে না। আগে সেই Division থেকে unmap করতে হবে।
8. Company নির্বাচন করলে ওই Company-এর eligible active Department list load হবে।

Patch-এ থাকা File:
- organization/forms.py
- templates/organization/division_form.html
- organization/tests.py

ব্যবহার:
1. বর্তমান Project-এর backup নিন।
2. ZIP Extract করুন।
3. Extract করা folder-এর file path অনুসারে Existing Project-এ copy/replace করুন।
4. এই UI পরিবর্তনে নতুন database migration প্রয়োজন নেই।
5. Project চালু করে Admin > Division Management > Add/Edit Division পরীক্ষা করুন।

Test:
organization app-এর 5টি automated test passed এবং Django system check passed।
