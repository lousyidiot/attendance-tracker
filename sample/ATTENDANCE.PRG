*============================================================
* ATTENDANCE.PRG — Attendance Tracker in Visual FoxPro
* Mirrors core.py logic: parse staff, parse punches,
* compute daily hours, and generate attendance report.
*============================================================

#DEFINE APP_TITLE  "Attendance Tracker"
#DEFINE STAFF_DBF  "STAFF.DBF"
#DEFINE PANCH_DBF  "PANCH.DBF"
#DEFINE ATTEND_DBF "ATTEND.DBF"
#DEFINE REPORT_DBF "REPORT.DBF"

SET TALK OFF
SET SAFETY OFF
SET DATE TO ANSI
SET CENTURY ON

DO MAIN_MENU
RETURN

*------------------------------------------------------------
* MAIN_MENU — Top-level navigation
*------------------------------------------------------------
PROCEDURE MAIN_MENU
    LOCAL cChoice
    DO WHILE .T.
        CLEAR
        @ 2, 20 SAY APP_TITLE
        @ 4, 10 SAY "1. Setup Tables"
        @ 5, 10 SAY "2. Manage Staff"
        @ 6, 10 SAY "3. Enter Punch Details"
        @ 7, 10 SAY "4. Compute Attendance"
        @ 8, 10 SAY "5. View / Print Report"
        @ 9, 10 SAY "6. Exit"
        @ 11, 10 SAY "Choose: " GET cChoice PICTURE "9" DEFAULT "6"
        READ

        DO CASE
            CASE cChoice = "1" ;  DO SETUP_TABLES
            CASE cChoice = "2" ;  DO MANAGE_STAFF
            CASE cChoice = "3" ;  DO MANAGE_PANCH
            CASE cChoice = "4" ;  DO COMPUTE_ATTENDANCE
            CASE cChoice = "5" ;  DO VIEW_REPORT
            CASE cChoice = "6" ;  EXIT
        ENDCASE
    ENDDO
ENDPROC

*------------------------------------------------------------
* SETUP_TABLES — Create .DBF tables if they don't exist
*------------------------------------------------------------
PROCEDURE SETUP_TABLES
    * --- STAFF table ---
    IF NOT FILE(STAFF_DBF)
        CREATE TABLE (STAFF_DBF) ;
            (EMP_CODE  C(10), ;
             EMP_NAME  C(50), ;
             COMPANY   C(40), ;
             DEPT      C(40), ;
             CATEGORY  C(20), ;
             SHIFT_GRP C(20), ;
             STATUS    C(10), ;
             EMP_TYPE  C(20))
        USE
        MESSAGEBOX("STAFF table created.", 64, APP_TITLE)
    ELSE
        MESSAGEBOX("STAFF table already exists.", 64, APP_TITLE)
    ENDIF

    * --- PANCH (punch) table ---
    IF NOT FILE(PANCH_DBF)
        CREATE TABLE (PANCH_DBF) ;
            (EMP_CODE  C(10), ;
             LOG_DATE  D,     ;
             LOG_TIME  T,     ;
             ATT_STATE C(10))   && "Check-In" or "Check-Out"
        USE
        MESSAGEBOX("PANCH table created.", 64, APP_TITLE)
    ELSE
        MESSAGEBOX("PANCH table already exists.", 64, APP_TITLE)
    ENDIF

    * --- ATTEND (computed daily attendance) table ---
    IF NOT FILE(ATTEND_DBF)
        CREATE TABLE (ATTEND_DBF) ;
            (EMP_CODE  C(10), ;
             ATT_DATE  D,     ;
             CHECKIN   T,     ;
             CHECKOUT  T,     ;
             HRS_WORK  N(5,2), ;
             ATT_STAT  C(25))   && Present / Absent / Partial (No Check-Out)
        USE
        MESSAGEBOX("ATTEND table created.", 64, APP_TITLE)
    ELSE
        MESSAGEBOX("ATTEND table already exists.", 64, APP_TITLE)
    ENDIF

    * --- REPORT table (joined staff + attendance) ---
    IF NOT FILE(REPORT_DBF)
        CREATE TABLE (REPORT_DBF) ;
            (EMP_CODE  C(10), ;
             EMP_NAME  C(50), ;
             DEPT      C(40), ;
             ATT_DATE  D,     ;
             HRS_WORK  N(5,2), ;
             ATT_STAT  C(25))
        USE
        MESSAGEBOX("REPORT table created.", 64, APP_TITLE)
    ELSE
        MESSAGEBOX("REPORT table already exists.", 64, APP_TITLE)
    ENDIF

    * Build indexes
    USE (STAFF_DBF)
    INDEX ON EMP_CODE TAG EMP_CODE
    USE

    USE (PANCH_DBF)
    INDEX ON EMP_CODE + DTOC(LOG_DATE) + TTOC(LOG_TIME) TAG EMP_DATE
    USE

    USE (ATTEND_DBF)
    INDEX ON EMP_CODE + DTOC(ATT_DATE) TAG EMP_DATE
    USE
ENDPROC

*------------------------------------------------------------
* MANAGE_STAFF — Add / Edit / Delete staff records
*------------------------------------------------------------
PROCEDURE MANAGE_STAFF
    USE (STAFF_DBF) ORDER EMP_CODE ALIAS staff SHARED
    LOCAL cOpt
    DO WHILE .T.
        CLEAR
        @ 1, 10 SAY "--- Staff Master ---"
        @ 3, 5  SAY "1. Add Employee"
        @ 4, 5  SAY "2. Edit Employee"
        @ 5, 5  SAY "3. Delete Employee"
        @ 6, 5  SAY "4. List All"
        @ 7, 5  SAY "5. Back"
        @ 9, 5  SAY "Choose: " GET cOpt PICTURE "9" DEFAULT "5"
        READ

        DO CASE
            CASE cOpt = "1"
                DO ADD_STAFF
            CASE cOpt = "2"
                DO EDIT_STAFF
            CASE cOpt = "3"
                DO DEL_STAFF
            CASE cOpt = "4"
                DO LIST_STAFF
            CASE cOpt = "5"
                EXIT
        ENDCASE
    ENDDO
    USE
ENDPROC

PROCEDURE ADD_STAFF
    LOCAL cCode, cName, cComp, cDept, cCat, cShift, cStat, cType
    CLEAR
    @ 1, 5 SAY "--- Add Employee ---"
    @ 3, 5 SAY "Emp Code   : " GET cCode  PICTURE "XXXXXXXXXX"
    @ 4, 5 SAY "Emp Name   : " GET cName  PICTURE "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
    @ 5, 5 SAY "Company    : " GET cComp  PICTURE "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
    @ 6, 5 SAY "Department : " GET cDept  PICTURE "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
    @ 7, 5 SAY "Category   : " GET cCat   PICTURE "XXXXXXXXXXXXXXXXXXXX"
    @ 8, 5 SAY "Shift Group: " GET cShift PICTURE "XXXXXXXXXXXXXXXXXXXX"
    @ 9, 5 SAY "Status     : " GET cStat  PICTURE "XXXXXXXXXX"
    @10, 5 SAY "Emp Type   : " GET cType  PICTURE "XXXXXXXXXXXXXXXXXXXX"
    READ

    IF NOT EMPTY(cCode)
        APPEND BLANK
        REPLACE EMP_CODE WITH ALLTRIM(cCode), ;
                EMP_NAME WITH ALLTRIM(cName), ;
                COMPANY  WITH ALLTRIM(cComp), ;
                DEPT     WITH ALLTRIM(cDept), ;
                CATEGORY WITH ALLTRIM(cCat),  ;
                SHIFT_GRP WITH ALLTRIM(cShift), ;
                STATUS   WITH ALLTRIM(cStat), ;
                EMP_TYPE WITH ALLTRIM(cType)
    ENDIF
ENDPROC

PROCEDURE EDIT_STAFF
    LOCAL cCode
    CLEAR
    @ 1, 5 SAY "Emp Code to edit: " GET cCode PICTURE "XXXXXXXXXX"
    READ
    SEEK ALLTRIM(cCode)
    IF FOUND()
        SCATTER MEMVAR MEMO
        @ 3, 5 SAY "Emp Name   : " GET m.EMP_NAME  PICTURE "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
        @ 4, 5 SAY "Department : " GET m.DEPT       PICTURE "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
        @ 5, 5 SAY "Status     : " GET m.STATUS     PICTURE "XXXXXXXXXX"
        READ
        GATHER MEMVAR MEMO FIELDS EMP_NAME, DEPT, STATUS
    ELSE
        MESSAGEBOX("Employee not found.", 48, APP_TITLE)
    ENDIF
ENDPROC

PROCEDURE DEL_STAFF
    LOCAL cCode
    CLEAR
    @ 1, 5 SAY "Emp Code to delete: " GET cCode PICTURE "XXXXXXXXXX"
    READ
    SEEK ALLTRIM(cCode)
    IF FOUND()
        IF MESSAGEBOX("Delete " + ALLTRIM(EMP_NAME) + "?", 4+32, APP_TITLE) = 6
            DELETE
            PACK
        ENDIF
    ELSE
        MESSAGEBOX("Employee not found.", 48, APP_TITLE)
    ENDIF
ENDPROC

PROCEDURE LIST_STAFF
    CLEAR
    @ 0, 0 SAY PADR("EMP CODE", 12) + PADR("NAME", 30) + PADR("DEPT", 25) + "STATUS"
    @ 1, 0 SAY REPLICATE("-", 79)
    LOCAL nRow
    nRow = 2
    GO TOP
    DO WHILE NOT EOF() AND nRow < 24
        @ nRow, 0 SAY PADR(EMP_CODE, 12) + PADR(EMP_NAME, 30) + PADR(DEPT, 25) + STATUS
        nRow = nRow + 1
        SKIP
    ENDDO
    WAIT "Press any key..."
ENDPROC

*------------------------------------------------------------
* MANAGE_PANCH — Enter punch (check-in / check-out) records
*------------------------------------------------------------
PROCEDURE MANAGE_PANCH
    USE (PANCH_DBF) ORDER EMP_DATE ALIAS panch SHARED
    LOCAL cOpt
    DO WHILE .T.
        CLEAR
        @ 1, 10 SAY "--- Punch Details ---"
        @ 3, 5  SAY "1. Add Punch Record"
        @ 4, 5  SAY "2. List Punches for a Date"
        @ 5, 5  SAY "3. Back"
        @ 7, 5  SAY "Choose: " GET cOpt PICTURE "9" DEFAULT "3"
        READ

        DO CASE
            CASE cOpt = "1" ;  DO ADD_PUNCH
            CASE cOpt = "2" ;  DO LIST_PUNCH
            CASE cOpt = "3" ;  EXIT
        ENDCASE
    ENDDO
    USE
ENDPROC

PROCEDURE ADD_PUNCH
    LOCAL cCode, dDate, tTime, cState
    CLEAR
    @ 1, 5 SAY "--- Add Punch ---"
    @ 3, 5 SAY "Emp Code  : " GET cCode  PICTURE "XXXXXXXXXX"
    @ 4, 5 SAY "Log Date  : " GET dDate  DEFAULT DATE()
    @ 5, 5 SAY "Log Time  : " GET tTime  DEFAULT DATETIME()
    @ 6, 5 SAY "State (I=Check-In, O=Check-Out): " GET cState PICTURE "X"
    READ

    LOCAL cAttState
    cAttState = IIF(UPPER(cState) = "I", "Check-In", "Check-Out")

    IF NOT EMPTY(cCode)
        APPEND BLANK
        REPLACE EMP_CODE  WITH ALLTRIM(cCode), ;
                LOG_DATE  WITH dDate,           ;
                LOG_TIME  WITH tTime,           ;
                ATT_STATE WITH cAttState
    ENDIF
ENDPROC

PROCEDURE LIST_PUNCH
    LOCAL dDate
    CLEAR
    @ 1, 5 SAY "Show punches for date: " GET dDate DEFAULT DATE()
    READ
    CLEAR
    @ 0, 0 SAY PADR("EMP CODE", 12) + PADR("LOG DATE", 14) + PADR("LOG TIME", 22) + "STATE"
    @ 1, 0 SAY REPLICATE("-", 70)
    LOCAL nRow
    nRow = 2
    GO TOP
    DO WHILE NOT EOF() AND nRow < 24
        IF LOG_DATE = dDate
            @ nRow, 0 SAY PADR(EMP_CODE,12) + PADR(DTOC(LOG_DATE),14) + ;
                          PADR(TTOC(LOG_TIME),22) + ATT_STATE
            nRow = nRow + 1
        ENDIF
        SKIP
    ENDDO
    WAIT "Press any key..."
ENDPROC

*------------------------------------------------------------
* COMPUTE_ATTENDANCE
* For each employee + date, pair the earliest Check-In with
* the latest Check-Out. Credit hours to the Check-In date
* (night-shift safe). Unpaired Check-Ins are discarded.
*------------------------------------------------------------
PROCEDURE COMPUTE_ATTENDANCE
    LOCAL dStart, dEnd
    CLEAR
    @ 1, 5 SAY "--- Compute Attendance ---"
    @ 3, 5 SAY "Start Date: " GET dStart DEFAULT DATE()
    @ 4, 5 SAY "End Date  : " GET dEnd   DEFAULT DATE()
    READ

    IF dStart > dEnd
        MESSAGEBOX("Start date must be <= End date.", 48, APP_TITLE)
        RETURN
    ENDIF

    * Clear existing computed records for this range
    USE (ATTEND_DBF) ORDER EMP_DATE ALIAS attend EXCLUSIVE
    DELETE FOR ATT_DATE >= dStart AND ATT_DATE <= dEnd
    PACK
    USE

    USE (STAFF_DBF)  ORDER EMP_CODE ALIAS staff  SHARED
    USE (PANCH_DBF)  ORDER EMP_DATE ALIAS panch  SHARED
    USE (ATTEND_DBF) ORDER EMP_DATE ALIAS attend EXCLUSIVE

    LOCAL dCur, cEmp, tIn, tOut, nHrs, cStat
    LOCAL lFoundIn, lFoundOut

    dCur = dStart
    DO WHILE dCur <= dEnd
        * Collect distinct employee codes who have punches on dCur
        SELECT DISTINCT EMP_CODE FROM panch ;
            WHERE LOG_DATE = dCur ;
            INTO CURSOR cDayEmps

        SELECT cDayEmps
        GO TOP
        DO WHILE NOT EOF()
            cEmp     = ALLTRIM(EMP_CODE)
            tIn      = {  / /  :  :  }
            tOut     = {  / /  :  :  }
            lFoundIn  = .F.
            lFoundOut = .F.

            * Find earliest Check-In on dCur for this employee
            SELECT panch
            GO TOP
            DO WHILE NOT EOF()
                IF ALLTRIM(panch.EMP_CODE) = cEmp AND panch.LOG_DATE = dCur
                    IF ALLTRIM(panch.ATT_STATE) = "Check-In"
                        IF NOT lFoundIn OR panch.LOG_TIME < tIn
                            tIn     = panch.LOG_TIME
                            lFoundIn = .T.
                        ENDIF
                    ENDIF
                ENDIF
                SKIP
            ENDDO

            * Find latest Check-Out on dCur OR dCur+1 (night shift)
            SELECT panch
            GO TOP
            DO WHILE NOT EOF()
                IF ALLTRIM(panch.EMP_CODE) = cEmp AND ;
                   (panch.LOG_DATE = dCur OR panch.LOG_DATE = dCur + 1)
                    IF ALLTRIM(panch.ATT_STATE) = "Check-Out"
                        IF NOT lFoundOut OR panch.LOG_TIME > tOut
                            tOut     = panch.LOG_TIME
                            lFoundOut = .T.
                        ENDIF
                    ENDIF
                ENDIF
                SKIP
            ENDDO

            * Only record if there is at least a Check-In
            IF lFoundIn
                IF lFoundOut AND tOut > tIn
                    nHrs  = (tOut - tIn) / 3600   && seconds → hours
                    cStat = "Present"
                ELSE
                    nHrs  = 0
                    cStat = "Partial (No Check-Out)"
                ENDIF

                SELECT attend
                APPEND BLANK
                REPLACE EMP_CODE WITH cEmp,   ;
                        ATT_DATE WITH dCur,    ;
                        CHECKIN  WITH tIn,     ;
                        CHECKOUT WITH tOut,    ;
                        HRS_WORK WITH nHrs,    ;
                        ATT_STAT WITH cStat
            ENDIF

            SELECT cDayEmps
            SKIP
        ENDDO

        * Mark employees with no punch records as Absent
        SELECT staff
        GO TOP
        DO WHILE NOT EOF()
            cEmp = ALLTRIM(staff.EMP_CODE)
            IF ALLTRIM(staff.STATUS) = "Active"
                * Check if already recorded
                SELECT attend
                LOCATE FOR ALLTRIM(EMP_CODE) = cEmp AND ATT_DATE = dCur
                IF NOT FOUND()
                    APPEND BLANK
                    REPLACE EMP_CODE WITH cEmp,    ;
                            ATT_DATE WITH dCur,    ;
                            HRS_WORK WITH 0,       ;
                            ATT_STAT WITH "Absent"
                ENDIF
            ENDIF
            SELECT staff
            SKIP
        ENDDO

        USE IN cDayEmps
        dCur = dCur + 1
    ENDDO

    USE IN staff
    USE IN panch
    USE IN attend

    * Build REPORT table (join attend + staff)
    DO BUILD_REPORT(dStart, dEnd)

    MESSAGEBOX("Attendance computed for " + DTOC(dStart) + ;
               " to " + DTOC(dEnd), 64, APP_TITLE)
ENDPROC

*------------------------------------------------------------
* BUILD_REPORT — Join ATTEND with STAFF into REPORT
*------------------------------------------------------------
PROCEDURE BUILD_REPORT(dStart, dEnd)
    USE (REPORT_DBF) EXCLUSIVE ALIAS rpt
    DELETE FOR ATT_DATE >= dStart AND ATT_DATE <= dEnd
    PACK
    USE

    SELECT attend.EMP_CODE, staff.EMP_NAME, staff.DEPT, ;
           attend.ATT_DATE, attend.HRS_WORK, attend.ATT_STAT ;
      FROM (ATTEND_DBF) attend ;
      JOIN (STAFF_DBF)  staff  ON ALLTRIM(attend.EMP_CODE) = ALLTRIM(staff.EMP_CODE) ;
     WHERE attend.ATT_DATE >= dStart AND attend.ATT_DATE <= dEnd ;
     ORDER BY attend.ATT_DATE, staff.DEPT, staff.EMP_NAME ;
      INTO TABLE (REPORT_DBF)

    MESSAGEBOX("Report table rebuilt.", 64, APP_TITLE)
ENDPROC

*------------------------------------------------------------
* VIEW_REPORT — Browse or print the attendance report
*------------------------------------------------------------
PROCEDURE VIEW_REPORT
    IF NOT FILE(REPORT_DBF)
        MESSAGEBOX("Run 'Compute Attendance' first.", 48, APP_TITLE)
        RETURN
    ENDIF

    LOCAL cOpt
    CLEAR
    @ 1, 10 SAY "--- View Report ---"
    @ 3, 5  SAY "1. Browse on screen"
    @ 4, 5  SAY "2. Print summary to printer"
    @ 5, 5  SAY "3. Export to CSV"
    @ 6, 5  SAY "4. Back"
    @ 8, 5  SAY "Choose: " GET cOpt PICTURE "9" DEFAULT "4"
    READ

    DO CASE
        CASE cOpt = "1"
            USE (REPORT_DBF) ORDER ATT_DATE ALIAS rpt SHARED
            BROWSE FIELDS ;
                EMP_CODE :H="Emp Code"  :W=10, ;
                EMP_NAME :H="Name"      :W=30, ;
                DEPT     :H="Dept"      :W=20, ;
                ATT_DATE :H="Date"      :W=12, ;
                HRS_WORK :H="Hrs"       :W=6,  ;
                ATT_STAT :H="Status"    :W=25  ;
                NOAPPEND NODELETE NOEDIT
            USE

        CASE cOpt = "2"
            DO PRINT_REPORT

        CASE cOpt = "3"
            DO EXPORT_CSV
    ENDCASE
ENDPROC

PROCEDURE PRINT_REPORT
    USE (REPORT_DBF) ORDER ATT_DATE ALIAS rpt SHARED
    SET PRINT ON
    ? PADR("EMP CODE",12) + PADR("NAME",30) + PADR("DEPT",20) + ;
      PADR("DATE",12) + PADR("HRS",7) + "STATUS"
    ? REPLICATE("-", 95)
    GO TOP
    DO WHILE NOT EOF()
        ? PADR(EMP_CODE,12) + PADR(EMP_NAME,30) + PADR(DEPT,20) + ;
          PADR(DTOC(ATT_DATE),12) + PADR(STR(HRS_WORK,5,2),7) + ATT_STAT
        SKIP
    ENDDO
    SET PRINT OFF
    USE
    MESSAGEBOX("Sent to printer.", 64, APP_TITLE)
ENDPROC

PROCEDURE EXPORT_CSV
    LOCAL cFile
    cFile = "attendance_report.csv"
    USE (REPORT_DBF) ALIAS rpt SHARED
    COPY TO (cFile) TYPE CSV
    USE
    MESSAGEBOX("Exported to " + cFile, 64, APP_TITLE)
ENDPROC

*============================================================
* END OF ATTENDANCE.PRG
*============================================================
