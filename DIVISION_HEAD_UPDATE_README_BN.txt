PoRR Division Head Role Update v1.0
===================================

এই update তোমার existing IDLC_PoRR_V.1.1 project-এর সঙ্গে merge করার জন্য।

নতুন Feature
------------
1. নতুন Division Head role.
2. Company-এর অধীনে Division তৈরি/সম্পাদনা/সক্রিয়/নিষ্ক্রিয়।
3. Admin web page থেকে Division-এর Department mapping পরিবর্তন।
4. একজন Division Head user ঠিক একটি Division-এর সঙ্গে যুক্ত থাকবে।
5. Division Head dashboard: consolidated summary, department-wise summary, category summary এবং document-wise details।
6. Division Head PDF/Excel report download করতে পারবে।
7. Dashboard, details এবং exports সবসময় বর্তমান Department mapping ব্যবহার করবে।
8. Division Head document create/edit/approve/reject/discontinue করতে পারবে না।
9. Division ও Department mapping পরিবর্তনের জন্য Organization Audit Event সংরক্ষণ হবে।

গুরুত্বপূর্ণ
-----------
- Update-এর আগে project folder এবং database (db.sqlite3 বা production database) backup নাও।
- এই patch ZIP-এ db.sqlite3, .env, storage PDF, .venv অন্তর্ভুক্ত নেই।
- Existing database delete করবে না।
- Existing project-এর root folder-এ এই ZIP extract করে একই path-এর file replace করবে।
- Migration চালানোর আগে backup নিশ্চিত করো।

Installation (Windows PowerShell)
---------------------------------
1. Existing project folder-এ PowerShell open করো।
2. Virtual environment activate করো (যদি আগে থেকেই active না থাকে):
   .\.venv\Scripts\Activate.ps1

3. Migration apply করো:
   python manage.py migrate

4. System check:
   python manage.py check

5. Local server চালাও:
   python manage.py runserver

Admin UI Setup
--------------
1. Admin/Super Admin account দিয়ে login করো।
2. Side panel থেকে Division Management খুলো।
3. Add Division নির্বাচন করো।
4. Company নির্বাচন করো; Department list load হবে।
5. Division Name/Code দাও এবং সংশ্লিষ্ট Departments select করে Save করো।
6. User Registration-এ যাও।
7. User Role = Division Head নির্বাচন করো।
8. Division dropdown থেকে একটি Division নির্বাচন করো।
9. CIF, Name, Email ও Password দিয়ে User তৈরি করো।
10. Division Head user login করলে তার Division-এর Dashboard এবং Reports দেখবে।

Department Mapping Change
-------------------------
Admin > Division Management > Edit / Mapping:
- নতুন Department select করে Save করলে সেটি Division-এর অন্তর্ভুক্ত হবে।
- কোনো Department unselect করে Save করলে সেটি ওই Division থেকে বাদ যাবে।
- একই Department একসঙ্গে একাধিক Division-এ map করা যাবে না।
- Department অন্য Division-এ দিতে হলে আগে পুরোনো Division থেকে remove করে পরে নতুন Division-এ assign করতে হবে।
- Division deactivate করলে তার assigned Division Head account disable হবে।
- Division re-activate করলে account প্রয়োজন অনুযায়ী User Management থেকে enable করতে হবে।

Migration Files
---------------
organization:
- 0002_division_department_mapping.py
- 0003_organization_audit_event.py

accounts:
- 0002_user_division_assignment.py
- 0003_alter_user_role.py

Test Status
-----------
Source-level validation performed:
- Django system check: passed
- Migrations on a fresh test SQLite database: passed
- makemigrations --check for accounts and organization: no changes detected
- Automated tests: 10 passed

তোমার Local database এবং actual Windows environment-এ migration চালিয়ে UAT করতে হবে।
এই update-কে VAPT-cleared বা production-certified release হিসেবে গণ্য করবে না।
