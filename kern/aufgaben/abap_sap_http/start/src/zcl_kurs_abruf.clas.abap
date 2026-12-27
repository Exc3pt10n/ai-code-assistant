CLASS zcl_kurs_abruf DEFINITION PUBLIC FINAL CREATE PUBLIC.
  PUBLIC SECTION.
    METHODS lies_json
      IMPORTING iv_url         TYPE string
      RETURNING VALUE(rv_json) TYPE string
      RAISING   zcx_kurs_abruf.
ENDCLASS.

CLASS zcl_kurs_abruf IMPLEMENTATION.
  METHOD lies_json.
  ENDMETHOD.
ENDCLASS.
