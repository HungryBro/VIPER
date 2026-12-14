# Endpoint ทั้งหมดและผลตรวจสิทธิ์ (T13 Q241, 14 ธ.ค. 2569)

ตรวจบน `viper_course_tmp` เท่านั้น: ยิงผ่าน vite `[::1]:5199` → uvicorn `:8011` (ไม่ `--reload`) ด้วยบัญชีทดสอบ id 101–105 และผู้ไม่ login ตรวจ `/api/auth/me` ก่อนทุกบทบาท · คอร์ส/บท/Lab/Template ที่ใช้สร้างใหม่ชื่อ "T13 audit" ของผู้ใช้ 102

บทบาท: **anon** ไม่ login · **admin** 101 · **เจ้าของ** 102 · **สอนอื่น** 103 (ผู้สอนคอร์สอื่น) · **เรียน** 104 (ลงทะเบียนแล้ว) · **นอก** 105 (ไม่ลงทะเบียน) · ตัวเลขคือ HTTP status, `-` ไม่ได้ยิง · 422/409 หลังผ่านการตรวจสิทธิ์ ; ในแถวเขียนข้อมูล ผู้ที่ไม่มีสิทธิ์ยิงด้วย body ที่ถูกต้อง

| method | path | ใครเรียกได้ | anon | admin | เจ้าของ | สอนอื่น | เรียน | นอก | หมายเหตุ |
|---|---|---|---|---|---|---|---|---|---|
| GET | `/api/auth/google/login` | ทุกคน | 503 | - | - | - | - | - | 503 = ไม่ได้ตั้งค่า Google บน server ทดสอบ |
| GET | `/api/auth/google/callback` | ทุกคน | 400 | - | - | - | - | - | 400 = ไม่มี state ของ OAuth |
| GET | `/api/auth/me` | ผู้ใช้ที่ login (ของตัวเอง) | 401 | 200 | 200 | 200 | 200 | 200 |  |
| POST | `/api/auth/logout` | ผู้ใช้ที่ login (ของตัวเอง) | 401 | 200 | 200 | 200 | 200 | 200 |  |
| GET | `/api/admin/audit-logs` | admin | 401 | 200 | 403 | 403 | 403 | 403 |  |
| GET | `/api/admin/audit-logs/actions` | admin | 401 | 200 | 403 | 403 | 403 | 403 |  |
| GET | `/api/admin/settings` | admin | 401 | 200 | 403 | 403 | 403 | 403 |  |
| PATCH | `/api/admin/settings` | admin | 401 | 200 | 403 | 403 | 403 | 403 |  |
| GET | `/api/admin/users` | admin | 401 | 200 | 403 | 403 | 403 | 403 |  |
| PATCH | `/api/admin/users/{user_id}` | admin | 401 | 422 | 403 | 403 | 403 | 403 | 422 ของ admin = ผ่านสิทธิ์ |
| PATCH | `/api/admin/templates/{template_id}/comments` | admin | 401 | 200 | 403 | 403 | 403 | 403 |  |
| GET | `/api/admin/trash` | admin | 401 | 200 | 403 | 403 | 403 | 403 |  |
| POST | `/api/admin/trash/{kind}/{item_id}/restore` | admin | 401 | 204 | 403 | 403 | 403 | 403 |  |
| GET | `/api/me/activity` | ผู้ใช้ที่ login (ของตัวเอง) | 401 | 200 | 200 | 200 | 200 | 200 |  |
| GET | `/api/me/summary` | ผู้ใช้ที่ login (ของตัวเอง) | 401 | 200 | 200 | 200 | 200 | 200 |  |
| GET | `/api/templates` | ทุกคน (เฉพาะ public/Official และของตัวเอง) | 200 | 200 | 200 | 200 | 200 | 200 |  |
| GET | `/api/templates/official` | ทุกคน (เฉพาะ public/Official และของตัวเอง) | 200 | 200 | 200 | 200 | 200 | 200 |  |
| GET | `/api/templates/mine` | ผู้ใช้ที่ login | 401 | 200 | 200 | 200 | 200 | 200 |  |
| POST | `/api/templates` | ผู้ใช้ที่ login | 401 | 201 | 201 | 201 | 201 | 201 |  |
| GET | `/api/templates/{template_id}` | ทุกคนถ้า public ; private: เจ้าของ + admin | 200 | 200 | 200 | 200 | 200 | 200 |  |
| POST | `/api/templates/{template_id}/load` | ผู้ใช้ที่ login ที่เห็น Template | 401 | 200 | 200 | 200 | 200 | 200 |  |
| GET | `/api/templates/{template_id}/comments` | ผู้ใช้ที่ login ที่เห็น Template | 401 | 200 | 200 | 200 | 200 | 200 |  |
| POST | `/api/templates/{template_id}/comments` | ผู้ใช้ที่ login ที่เห็น Template | 401 | 201 | 201 | 201 | 201 | 201 |  |
| DELETE | `/api/templates/{template_id}/comments/{comment_id}` | ผู้เขียน comment | 401 | 403 | 204 | 403 | 403 | 403 |  |
| DELETE | `/api/templates/{template_id}` | เจ้าของ Template (Official: admin/ผู้สอน) | 401 | 403 | 204 | 403 | 403 | 403 |  |
| PATCH | `/api/templates/{template_id}` | เจ้าของ Template (Official: admin/ผู้สอน) | 401 | 403 | 200 | 403 | 403 | 403 |  |
| GET | `/api/templates/{template_id}/cover` | เท่ากับการเปิด Template | 404 | 404 | 404 | 404 | 404 | 404 | Template ที่ใช้ไม่มีปก |
| POST | `/api/templates/{template_id}/cover` | เจ้าของ Template (Official: admin/ผู้สอน) | 401 | 403 | 200 | 403 | 403 | 403 | Template ที่ใช้ไม่มีปก |
| GET | `/api/courses` | ทุกคน (เฉพาะ Published) | 200 | 200 | 200 | 200 | 200 | 200 |  |
| GET | `/api/courses/managed` | admin + ผู้สอน (คอร์สของตัวเอง) | 401 | 200 | 200 | 200 | 403 | 403 |  |
| POST | `/api/courses` | admin + ผู้สอน | 401 | 201 | 201 | 201 | 403 | 403 |  |
| GET | `/api/courses/{course_id}` | ทุกคนถ้า Published (ผู้ไม่ลงทะเบียนเห็นบทแบบล็อก) ; Draft: ผู้จัดการ | 200 | 200 | 200 | 200 | 200 | 200 |  |
| PATCH | `/api/courses/{course_id}` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| POST | `/api/courses/{course_id}/status` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| DELETE | `/api/courses/{course_id}` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 204 | 204 | 404 | 404 | 404 |  |
| POST | `/api/courses/{course_id}/enroll` | ผู้ใช้ที่ login ในคอร์ส Published ที่ไม่ได้จัดการ | 401 | 409 | 409 | 404 | - | 200 |  |
| POST | `/api/courses/{course_id}/unenroll` | ผู้ลงทะเบียน | 401 | - | - | - | - | 200 |  |
| GET | `/api/courses/{course_id}/enrollments` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| GET | `/api/courses/{course_id}/lessons` | ทุกคนถ้า Published (ผู้ไม่ลงทะเบียนเห็นบทแบบล็อก) ; Draft: ผู้จัดการ | 200 | 200 | 200 | 200 | 200 | 200 |  |
| POST | `/api/courses/{course_id}/lessons` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 201 | 201 | 404 | 404 | 404 |  |
| GET | `/api/lessons/{lesson_id}` | ทุกคนถ้า Published (ผู้ไม่ลงทะเบียนเห็นบทแบบล็อก) ; Draft: ผู้จัดการ | 200 | 200 | 200 | 200 | 200 | 200 |  |
| PATCH | `/api/lessons/{lesson_id}` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| DELETE | `/api/lessons/{lesson_id}` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 204 | 204 | 404 | 404 | 404 |  |
| POST | `/api/lessons/{lesson_id}/move` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| POST | `/api/lessons/{lesson_id}/assets` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 201 | 201 | 403 | 403 | 403 |  |
| POST | `/api/lessons/{lesson_id}/assets/link` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 201 | 201 | 403 | 403 | 403 |  |
| GET | `/api/lessons/{lesson_id}/assets` | ผู้เรียนที่ลงทะเบียน + ผู้จัดการคอร์ส (เจ้าของ + admin) | 404 | 200 | 200 | 404 | 200 | 404 |  |
| GET | `/api/lesson-assets/{asset_id}/file` | ผู้เรียนที่ลงทะเบียน + ผู้จัดการคอร์ส (เจ้าของ + admin) | 404 | 200 | 200 | 404 | 200 | 404 |  |
| PATCH | `/api/lesson-assets/{asset_id}` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| DELETE | `/api/lesson-assets/{asset_id}` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 204 | 204 | 404 | 404 | 404 |  |
| GET | `/api/lessons/{lesson_id}/activity` | ผู้เรียนที่ลงทะเบียน + ผู้จัดการคอร์ส (เจ้าของ + admin) | 404 | 200 | 200 | 404 | 200 | 404 |  |
| POST | `/api/lessons/{lesson_id}/activity` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 201 | 201 | 404 | 404 | 404 |  |
| POST | `/api/lessons/{lesson_id}/activity/answer` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| GET | `/api/lessons/{lesson_id}/activity/answer-versions` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| POST | `/api/lessons/{lesson_id}/activity/answer-versions/{version}/restore` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 404 | 404 | 404 |  |
| PUT | `/api/lessons/{lesson_id}/activity` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| POST | `/api/lessons/{lesson_id}/activity/reference/run` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| POST | `/api/lessons/{lesson_id}/activity/reference/files` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 404 | 404 | 403 | 403 | 403 | 404 ของผู้จัดการ = เฉลยไม่มีผลรันให้เก็บ |
| DELETE | `/api/lessons/{lesson_id}/activity` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 404 | 404 | 404 |  |
| POST | `/api/lessons/{lesson_id}/activity/hints/next` | ผู้เรียนที่ลงทะเบียน | 401 | 404 | 404 | 404 | 200 | 404 | คืนข้อความคำใบ้ที่เพิ่งเปิดตามตั้งใจ |
| GET | `/api/lessons/{lesson_id}/answer-template` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| PUT | `/api/lessons/{lesson_id}/answer-template` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| GET | `/api/lessons/{lesson_id}/draft` | ผู้เรียนที่ลงทะเบียน + ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 404 | 200 | 404 |  |
| PUT | `/api/lessons/{lesson_id}/draft` | ผู้เรียนที่ลงทะเบียน + ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 404 | 200 | 404 |  |
| POST | `/api/lessons/{lesson_id}/submissions` | ผู้เรียนที่ลงทะเบียน | 401 | 403 | 403 | 404 | 201 | 404 |  |
| GET | `/api/lessons/{lesson_id}/submissions/mine` | ผู้เรียนที่ลงทะเบียน | 401 | 404 | 404 | 404 | 200 | 404 | ผู้จัดการได้ 404 (ไม่ได้ลงทะเบียน) |
| GET | `/api/submissions/{submission_id}` | ผู้ส่ง + ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 404 | 200 | 404 |  |
| GET | `/api/lessons/{lesson_id}/submissions` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| GET | `/api/submissions` | ผู้ใช้ที่ login (เห็นตามสิทธิ์ของตัวเอง) | 401 | 200 | 200 | 200 | 200 | 200 |  |
| PATCH | `/api/submissions/{submission_id}/score` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 404 | 403 | 404 |  |
| POST | `/api/lessons/{lesson_id}/submissions/regrade` | ผู้จัดการคอร์ส (เจ้าของ + admin) | 401 | 200 | 200 | 403 | 403 | 403 |  |
| POST | `/api/feature/sift` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/feature/orb` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/feature/surf` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/match/bf` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/match/flann` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/alignment/homography` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/alignment/affine` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/quality/brisque` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/quality/psnr` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/quality/ssim` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/classify/otsu` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/classify/snake` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| GET | `/api/detection/models` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 200 | 200 | 200 | 200 | 200 |  |
| POST | `/api/detection/train/start` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| GET | `/api/detection/train/jobs/{job_id}` | เจ้าของงานเทรน + admin | 401 | 404 | 404 | 404 | 404 | 404 | ใช้ job ที่ไม่มีจริง: สิทธิ์เจ้าของงานตรวจด้วย unit test เท่านั้น |
| POST | `/api/detection/train/jobs/{job_id}/cancel` | เจ้าของงานเทรน + admin | 401 | 404 | 404 | 404 | 404 | 404 | ใช้ job ที่ไม่มีจริง: สิทธิ์เจ้าของงานตรวจด้วย unit test เท่านั้น |
| POST | `/api/detection/dataset` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/detection/train` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/detection/detect` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/detection/gradcam` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/evaluation/classification` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/evaluation/classification/yolo` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/evaluation/detection` | ผู้ใช้ที่ login (ไฟล์ของบท: เฉพาะผู้อ่านบทได้) | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (body ไม่ถูก ไม่มีอะไรรัน) |
| POST | `/api/upload` | ผู้ใช้ที่ login | 401 | 422 | 422 | 422 | 422 | 422 | 422 = ผ่านสิทธิ์ (ไม่แนบไฟล์) |
| GET | `/api/health/db` | ทุกคน | 200 | 200 | 200 | 200 | 200 | 200 |  |
| GET | `/api/templates/{template_id}` (private) | ทุกคนถ้า public ; private: เจ้าของ + admin | 404 | 200 | 200 | 404 | 404 | 404 | Template ส่วนตัวของผู้ใช้ 102 |
| GET | `/api/templates/{template_id}/comments` (private) | ผู้ใช้ที่ login ที่เห็น Template | 401 | 200 | 200 | 404 | 404 | 404 | Template ส่วนตัวของผู้ใช้ 102 |
| GET | `/api/templates/{template_id}/cover` (private) | เท่ากับการเปิด Template | 404 | 404 | 404 | 404 | 404 | 404 | Template ส่วนตัวของผู้ใช้ 102 |
| POST | `/api/templates/{template_id}/load` (private) | ผู้ใช้ที่ login ที่เห็น Template | 401 | 200 | 200 | 404 | 404 | 404 | Template ส่วนตัวของผู้ใช้ 102 |
| PATCH | `/api/templates/{template_id}` (private) | เจ้าของ Template (Official: admin/ผู้สอน) | 401 | 403 | 200 | 404 | 404 | 404 | Template ส่วนตัวของผู้ใช้ 102 |
| POST | `/api/templates/{template_id}/comments` (private) | ผู้ใช้ที่ login ที่เห็น Template | 401 | 403 | 201 | 404 | 404 | 404 | Template ส่วนตัวของผู้ใช้ 102 |
| DELETE | `/api/templates/{template_id}` (private) | เจ้าของ Template (Official: admin/ผู้สอน) | 401 | 403 | 204 | 404 | 404 | 404 | Template ส่วนตัวของผู้ใช้ 102 |
| GET | `/api/templates/{template_id}/cover` (private, มีปก) | เท่ากับการเปิด Template | 404 | 200 | 200 | 404 | 404 | 404 | Template ส่วนตัวของผู้ใช้ 102 |

## นอก router

| path | ใครเรียกได้ | ผลที่ตรวจ |
|---|---|---|
| `/static/*` (ไฟล์ใน `outputs/`) | ทุกคนที่รู้ URL (ของเดิม) | ตรวจเฉพาะส่วนที่ปิด |
| `/static/private/*`, `/static/backups/*` | ไม่มีใคร | anon ได้ 404 รวมตัวพิมพ์ใหญ่และ `//` |
| `/docs`, `/redoc`, `/openapi.json` | ทุกคน (ค่าเริ่มต้นของ FastAPI ของเดิม) | 200 ที่ backend · ให้ตัดสินก่อน deploy |

## ตรวจข้อมูลรั่ว (60/60 ผ่าน)

- คอร์ส Draft: anon / นอก / สอนอื่น / เรียน อ่านคอร์ส บท Lab ไฟล์ ไม่ได้ และไม่อยู่ในรายการ
- คอร์ส Published: ผู้ไม่ลงทะเบียนเห็นบทแบบล็อกไม่มีเนื้อหา ไม่ได้ Lab และไฟล์ของบท
- `publish_blockers` เป็น null สำหรับผู้ที่ไม่ได้จัดการคอร์ส
- ไฟล์ที่ซ่อนจากผู้เรียนเปิด/อยู่ในรายการ/ใช้ประมวลผลไม่ได้ · Template เฉลยเปิดหรืออยู่ในรายการไม่ได้
- ชนิด/ชื่อโหนดซ่อนและข้อความคำใบ้ที่ยังไม่เปิด ไม่อยู่ใน response ของ anon / นอก / สอนอื่น / เรียน (ยกเว้น `hints/next` ของผู้เรียนซึ่งคือการเปิดคำใบ้)

ไม่พบ endpoint ที่สิทธิ์ผิดหรือข้อมูลรั่ว
