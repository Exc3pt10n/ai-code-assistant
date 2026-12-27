REPORT zumsatz_liste.

TYPES: BEGIN OF ty_umsatz,
         mandt    TYPE c LENGTH 3,
         kunde    TYPE c LENGTH 10,
         name     TYPE c LENGTH 35,
         umsatz   TYPE p LENGTH 13 DECIMALS 2,
         waehrung TYPE c LENGTH 5,
       END OF ty_umsatz,
       ty_umsaetze TYPE STANDARD TABLE OF ty_umsatz WITH DEFAULT KEY.

CLASS lcl_liste DEFINITION FINAL.
  PUBLIC SECTION.
    METHODS lies
      RETURNING VALUE(rt_umsaetze) TYPE ty_umsaetze.
    METHODS zeige
      CHANGING ct_umsaetze TYPE ty_umsaetze.
ENDCLASS.

CLASS lcl_liste IMPLEMENTATION.
  METHOD lies.
    rt_umsaetze = VALUE #(
      ( mandt = '100' kunde = '0000004711' name = 'Abel GmbH' umsatz = '1250.00' waehrung = 'EUR' )
      ( mandt = '100' kunde = '0000004712' name = 'Berg KG'   umsatz = '830.50'  waehrung = 'EUR' )
      ( mandt = '100' kunde = '0000004713' name = 'Celik AG'  umsatz = '2210.75' waehrung = 'EUR' ) ).
  ENDMETHOD.

  METHOD zeige.
    LOOP AT ct_umsaetze INTO DATA(ls_umsatz).
      WRITE: / ls_umsatz-kunde, ls_umsatz-name, ls_umsatz-umsatz, ls_umsatz-waehrung.
    ENDLOOP.
  ENDMETHOD.
ENDCLASS.

START-OF-SELECTION.
  DATA(lo_liste) = NEW lcl_liste( ).
  DATA(lt_umsaetze) = lo_liste->lies( ).
  lo_liste->zeige( CHANGING ct_umsaetze = lt_umsaetze ).
