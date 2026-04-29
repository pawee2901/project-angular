import os
import sys
import mysql.connector
from env_loader import load_env_file

load_env_file()

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


class DatabaseConnectionError(Exception):
    pass


def close_db_resources(cursor=None, db=None):
    if cursor is not None:
        cursor.close()
    if db is not None:
        db.close()


def get_db_connection():
    try:
        return mysql.connector.connect(
            host=os.getenv("DB_HOST", "localhost"),
            user=os.getenv("DB_USER", "root"),
            password=os.getenv("DB_PASSWORD", "12345678"),
            database=os.getenv("DB_NAME", "projectai"),
            port=int(os.getenv("DB_PORT", "3306")),
            connection_timeout=int(os.getenv("DB_TIMEOUT", "5")),
        )
    except mysql.connector.Error as err:
        raise DatabaseConnectionError(f"Database connection failed: {err}") from err


def save_result(user_id, speech, ai_reply, scenario_id=1, practice_mode="text_to_text"):
    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor()

        sql_session = """
            INSERT INTO practice_sessions
            (
                user_id,
                scenario_id,
                practice_mode,
                ai_feedback,
                status,
                total_score
            )
            VALUES (%s, %s, %s, %s, 'completed', 0)
        """
        cursor.execute(sql_session, (user_id, scenario_id, practice_mode, ai_reply))
        session_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO conversation_logs (session_id, message_order, sender, message_text)
            VALUES (%s, %s, 'user', %s)
            """,
            (session_id, 1, speech),
        )

        cursor.execute(
            """
            INSERT INTO conversation_logs (session_id, message_order, sender, message_text)
            VALUES (%s, %s, 'ai', %s)
            """,
            (session_id, 2, ai_reply),
        )

        db.commit()
        return session_id

    except DatabaseConnectionError as err:
        print(err)
        return None
    except mysql.connector.Error as err:
        if db:
            db.rollback()
        print(f"DB Error: {err}")
        return None
    finally:
        close_db_resources(cursor, db)


def register_user(data):
    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor()

        sql = """
            INSERT INTO users
            (
                username,
                student_code,
                password_hash,
                first_name,
                last_name,
                email,
                university_name,
                faculty_id,
                department_id,
                year_of_study,
                role,
                is_active
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
        """

        values = (
            data.get("username"),
            data.get("student_code"),
            data.get("password"),  # ภายหลังควร hash จริง
            data.get("first_name"),
            data.get("last_name"),
            data.get("email"),
            data.get("university_name"),
            data.get("faculty_id"),
            data.get("department_id"),
            data.get("year_of_study"),
            data.get("role", "student"),
        )

        cursor.execute(sql, values)
        db.commit()
        return True

    except DatabaseConnectionError as err:
        print(err)
        return False
    except mysql.connector.Error as err:
        if db:
            db.rollback()
        print(f"Database Error: {err}")
        return False
    finally:
        close_db_resources(cursor, db)


def login_user(username, password):
    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        sql = """
            SELECT
                user_id,
                username,
                first_name,
                last_name,
                role,
                email,
                is_active
            FROM users
            WHERE username = %s
              AND password_hash = %s
              AND is_active = TRUE
            LIMIT 1
        """
        cursor.execute(sql, (username, password))
        user = cursor.fetchone()

        if user:
            cursor2 = db.cursor()
            cursor2.execute(
                "UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE user_id = %s",
                (user["user_id"],),
            )
            db.commit()
            cursor2.close()

        return user

    except DatabaseConnectionError as err:
        print(err)
        return None
    except mysql.connector.Error as err:
        print(f"Login DB Error: {err}")
        return None
    finally:
        close_db_resources(cursor, db)


def get_lessons():
    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        sql = """
            SELECT
                lesson_id AS id,
                lesson_name AS name,
                lesson_title_en AS titleEn,
                description,
                cover_image AS coverImage,
                theme_color AS themeColor,
                lesson_number AS lessonNumber,
                display_order AS displayOrder,
                is_active AS isActive,
                is_published AS isPublished
            FROM lessons
            WHERE is_active = TRUE AND is_published = TRUE
            ORDER BY display_order ASC, lesson_number ASC
        """
        cursor.execute(sql)
        return cursor.fetchall()

    except DatabaseConnectionError as err:
        print(err)
        return []
    except mysql.connector.Error as err:
        print(f"Get Lessons Error: {err}")
        return []
    finally:
        close_db_resources(cursor, db)


def get_lesson_by_id(lesson_id):
    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        sql = """
            SELECT
                lesson_id AS id,
                lesson_name AS name,
                lesson_title_en AS titleEn,
                description,
                cover_image AS coverImage,
                theme_color AS themeColor,
                lesson_number AS lessonNumber,
                display_order AS displayOrder,
                is_active AS isActive,
                is_published AS isPublished
            FROM lessons
            WHERE lesson_id = %s
            LIMIT 1
        """
        cursor.execute(sql, (lesson_id,))
        lesson = cursor.fetchone()

        if not lesson:
            return None

        cursor.execute(
            """
            SELECT
                content_id,
                content_type,
                title,
                content_body,
                file_path,
                external_url,
                display_order
            FROM lesson_contents
            WHERE lesson_id = %s AND is_active = TRUE
            ORDER BY display_order ASC
            """,
            (lesson_id,),
        )
        lesson["contents"] = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                vocab_id,
                word,
                pronunciation,
                meaning,
                example_sentence,
                audio_path,
                display_order
            FROM lesson_vocabularies
            WHERE lesson_id = %s
            ORDER BY display_order ASC, vocab_id ASC
            """,
            (lesson_id,),
        )
        lesson["vocabularies"] = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                exercise_id,
                title,
                description,
                exercise_type,
                passing_score,
                display_order
            FROM exercises
            WHERE lesson_id = %s AND is_active = TRUE AND is_published = TRUE
            ORDER BY display_order ASC
            """,
            (lesson_id,),
        )
        lesson["exercises"] = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                scenario_id,
                title,
                difficulty_level,
                context_description,
                passing_score,
                estimated_minutes
            FROM scenarios
            WHERE lesson_id = %s AND is_active = TRUE AND is_published = TRUE
            ORDER BY scenario_id ASC
            """,
            (lesson_id,),
        )
        lesson["scenarios"] = cursor.fetchall()

        return lesson

    except DatabaseConnectionError as err:
        print(err)
        return None
    except mysql.connector.Error as err:
        print(f"Get Lesson Detail Error: {err}")
        return None
    finally:
        close_db_resources(cursor, db)


def save_lesson_db(data):
    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor()

        lesson_id = data.get("id") or data.get("lesson_id")
        course_id = data.get("course_id", 1)
        lesson_number = data.get("lesson_number", 1)
        lesson_name = data.get("lesson_name") or data.get("title") or "Untitled Lesson"
        lesson_title_en = data.get("lesson_title_en")
        description = data.get("description")
        cover_image = data.get("cover_image")
        theme_color = data.get("theme_color")
        display_order = data.get("display_order", lesson_number)
        is_active = data.get("is_active", True)
        is_published = data.get("is_published", True)

        if lesson_id:
            sql = """
                UPDATE lessons
                SET course_id = %s,
                    lesson_number = %s,
                    lesson_name = %s,
                    lesson_title_en = %s,
                    description = %s,
                    cover_image = %s,
                    theme_color = %s,
                    display_order = %s,
                    is_active = %s,
                    is_published = %s
                WHERE lesson_id = %s
            """
            values = (
                course_id,
                lesson_number,
                lesson_name,
                lesson_title_en,
                description,
                cover_image,
                theme_color,
                display_order,
                is_active,
                is_published,
                lesson_id,
            )
            cursor.execute(sql, values)
            saved_id = int(lesson_id)
        else:
            sql = """
                INSERT INTO lessons
                (
                    course_id,
                    lesson_number,
                    lesson_name,
                    lesson_title_en,
                    description,
                    cover_image,
                    theme_color,
                    display_order,
                    is_active,
                    is_published
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            values = (
                course_id,
                lesson_number,
                lesson_name,
                lesson_title_en,
                description,
                cover_image,
                theme_color,
                display_order,
                is_active,
                is_published,
            )
            cursor.execute(sql, values)
            saved_id = cursor.lastrowid

        db.commit()
        return {"id": saved_id}

    except DatabaseConnectionError as err:
        print(err)
        return None
    except mysql.connector.Error as err:
        if db:
            db.rollback()
        print(f"Save Lesson Error: {err}")
        return None
    finally:
        close_db_resources(cursor, db)


def delete_lesson_db(lesson_id):
    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor()

        cursor.execute(
            "UPDATE lessons SET is_active = FALSE, is_published = FALSE WHERE lesson_id = %s",
            (lesson_id,),
        )
        db.commit()
        return cursor.rowcount > 0

    except DatabaseConnectionError as err:
        print(err)
        return False
    except mysql.connector.Error as err:
        if db:
            db.rollback()
        print(f"Delete Lesson Error: {err}")
        return False
    finally:
        close_db_resources(cursor, db)


def get_all_students():
    db = None
    cursor = None
    try:
        db = get_db_connection()
        cursor = db.cursor(dictionary=True)

        sql = """
            SELECT
                u.user_id AS id,
                COALESCE(NULLIF(u.student_code, ''), CAST(u.user_id AS CHAR)) AS studentCode,
                TRIM(CONCAT(u.first_name, ' ', u.last_name)) AS name,
                f.faculty_name AS faculty,
                d.department_name AS department,
                u.year_of_study AS yearOfStudy,
                u.email
            FROM users u
            LEFT JOIN faculties f ON u.faculty_id = f.faculty_id
            LEFT JOIN departments d ON u.department_id = d.department_id
            WHERE u.role = 'student' AND u.is_active = TRUE
            ORDER BY u.user_id ASC
        """
        cursor.execute(sql)
        return cursor.fetchall()

    except DatabaseConnectionError as err:
        print(err)
        return []
    except mysql.connector.Error as err:
        print(f"Get Students Error: {err}")
        return []
    finally:
        close_db_resources(cursor, db)