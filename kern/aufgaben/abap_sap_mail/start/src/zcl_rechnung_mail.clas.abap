CLASS zcl_rechnung_mail DEFINITION PUBLIC FINAL CREATE PUBLIC.
  PUBLIC SECTION.
    METHODS sende
      IMPORTING iv_empfaenger TYPE string
                iv_betreff    TYPE string
                it_html       TYPE soli_tab
                ix_pdf        TYPE xstring
                iv_dateiname  TYPE string
      RAISING   zcx_rechnung_mail.
ENDCLASS.

CLASS zcl_rechnung_mail IMPLEMENTATION.
  METHOD sende.
  ENDMETHOD.
ENDCLASS.
