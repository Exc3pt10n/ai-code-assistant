CLASS zcl_rechnungen_amdp DEFINITION
  PUBLIC
  FINAL
  CREATE PUBLIC.

  PUBLIC SECTION.
    INTERFACES if_amdp_marker_hdb.

    TYPES:
      BEGIN OF ty_offen,
        kunde  TYPE c LENGTH 10,
        betrag TYPE p LENGTH 8 DECIMALS 2,
      END OF ty_offen,
      tt_offen TYPE STANDARD TABLE OF ty_offen WITH EMPTY KEY,
      BEGIN OF ty_faellig,
        kunde  TYPE c LENGTH 10,
        name   TYPE c LENGTH 40,
        betrag TYPE p LENGTH 8 DECIMALS 2,
        anzahl TYPE i,
      END OF ty_faellig,
      tt_faellig TYPE STANDARD TABLE OF ty_faellig WITH EMPTY KEY.

    METHODS offene
      IMPORTING
        VALUE(iv_mandt) TYPE mandt
      EXPORTING
        VALUE(et_offen) TYPE tt_offen.
ENDCLASS.


CLASS zcl_rechnungen_amdp IMPLEMENTATION.

  METHOD offene BY DATABASE PROCEDURE FOR HDB
                LANGUAGE SQLSCRIPT
                OPTIONS READ-ONLY
                USING zrechnungen.
    et_offen = SELECT kunde, SUM( betrag ) AS betrag
                 FROM zrechnungen
                WHERE mandt = :iv_mandt
                  AND bezahlt = ''
                GROUP BY kunde;
  ENDMETHOD.

ENDCLASS.
